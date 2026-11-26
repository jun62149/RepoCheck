from repocheck.config import Limits
from repocheck.repository import RepositoryError
from repocheck.scanner import scan_repository


URL = "https://github.com/example/project"


def test_commit_inventory_and_safe_entries(local_repository):
    _, commit = local_repository
    result, status = scan_repository(URL)
    assert status == 200 and result.commit_sha == commit
    overview = result.completeness
    assert overview.readmes[0].path == "README.md"
    assert overview.readmes[0].sections == ["installation", "configuration", "startup"]
    assert {item.kind for item in overview.dependency_manifests} == {"python", "node", "go", "rust", "java", "dotnet"}
    assert {(item.path, item.kind) for item in overview.startup_entries} >= {
        ("app.py", "python"), ("cmd/main.go", "go"), ("web/package.json", "node_package_script"),
    }
    assert {item.path for item in overview.cross_platform_files} == {"Dockerfile", "gradlew"}
    assert result.coverage.tree_complete and result.coverage.skipped == {
        "submodule": 1, "symlink": 1, "binary": 1, "unsupported_encoding": 1,
    }
    assert not {item.path for item in result.findings} & {"untracked.py", "outside-link", "external-module"}
    assert result.status == "partial"


def test_windows_script_and_path_context(local_repository):
    result, _ = scan_repository(URL)
    scripts = [item for item in result.findings if item.rule_id == "WIN001"]
    assert {(item.file_type, item.certainty, item.severity) for item in scripts} == {
        (kind, "observed", "low") for kind in ("batch", "command", "powershell", "vbscript")
    }
    paths = [item for item in result.findings if item.category == "hardcoded_path"]
    assert {(item.rule_id, item.line) for item in paths if item.path == "app.py"} == {
        ("PATH001", 1), ("PATH002", 2), ("PATH003", 3), ("PATH004", 4),
    }
    assert next(item for item in paths if item.path == "README.md").severity == "info"
    assert not any(item.path == "test/example.py" for item in paths)


def test_sensitive_facts_and_redaction(local_repository, fake_values, caplog):
    result, _ = scan_repository(URL)
    sensitive = [item for item in result.findings if item.category == "sensitive_information"]
    assert {item.rule_id for item in sensitive} == {f"SEC{i:03}" for i in range(1, 7)}
    assert [(i.path, i.line, i.certainty) for i in sensitive if i.rule_id == "SEC005"] == [
        (".env.production", None, "observed"),
    ]
    assert all("[REDACTED]" in item.evidence and item.certainty == "suspected"
               for item in sensitive if item.rule_id != "SEC005")
    assert not any(raw in result.model_dump_json() + caplog.text for raw in fake_values.values())


def test_scan_budgets(local_repository):
    result, status = scan_repository(
        URL, Limits(file_bytes=100, text_candidates=2, total_bytes=110, line_chars=12, inventory_items=1),
    )
    assert status == 200 and result.status == "partial"
    assert result.coverage.files_read <= 2
    assert result.coverage.bytes_read <= 110
    assert result.coverage.skipped.keys() >= {
        "file_size_limit", "text_candidate_limit", "line_limit", "inventory_limit",
    }
    assert result.completeness.readmes[0].sections is None
    total, _ = scan_repository(URL, Limits(total_bytes=1))
    assert total.status == "partial" and total.coverage.skipped["total_bytes_limit"] > 0
    tree, _ = scan_repository(URL, Limits(tree_entries=1))
    assert tree.status == "partial" and not tree.coverage.tree_complete
    assert tree.coverage.entries_seen == 1 and tree.coverage.skipped["tree_entry_limit"] == 1
    full, _ = scan_repository(URL)
    capped, _ = scan_repository(URL, Limits(findings=0))
    assert capped.status == "partial" and capped.findings == []
    assert capped.coverage.skipped["finding_limit"] == len(full.findings) > 0


def test_tree_output_limit_failure(local_repository):
    result, status = scan_repository(URL, Limits(tree_output_bytes=16))
    assert status == 413 and result.status == "failed" and result.error.code == "tree_size_limit"
    assert result.commit_sha == local_repository[1]


def test_mid_scan_timeout_retains_inventory(local_repository, monkeypatch):
    repository, _ = local_repository

    def timeout(*_args):
        raise RepositoryError("scan_timeout", "Repository scan reached its time budget.", 504)

    monkeypatch.setattr(repository, "blobs", timeout)
    result, status = scan_repository(URL)
    assert status == 200 and result.status == "partial" and result.error is None
    assert result.coverage.tree_complete and result.coverage.files_read == 0
    assert result.completeness.readmes[0].sections is None
    assert "scan_timeout" in {item.code for item in result.warnings}
