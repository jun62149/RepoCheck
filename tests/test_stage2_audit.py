import json
import logging
import shutil
import subprocess
from collections import Counter
from contextlib import contextmanager
from unittest.mock import Mock

import pytest

from repocheck import api, rules
from repocheck.config import Limits
from repocheck.repository import GitRepository, RepositoryError, acquire_repository, normalize_url
from repocheck.scanner import scan_repository
from test_api import request


URL = "https://github.com/example/project"
# Artificial strings with public format prefixes. No value was issued by a provider.
CLASSIC_PAT = "ghp_" + "StageTwoSyntheticOnly" + "0" * 15
FINE_PAT = "github_pat_" + "A" * 22 + "_" + "0" * 59
SK = "sk-StageTwoSyntheticOnly90123"
FAKE_PASSWORD = "aB$9&!^*?#-demo"


@pytest.fixture
def audit_tree(repository_workspace, monkeypatch):
    def build(files):
        git = shutil.which("git")
        assert git is not None
        repository = GitRepository(git, repository_workspace)
        checkout = repository_workspace / "audit-tree"
        checkout.mkdir()
        repository.path = checkout / ".git"
        for name, content in files.items():
            path = checkout / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode("utf-8"))

        def run(*args):
            subprocess.run(
                [*repository.command, "-C", str(checkout), *args],
                env=repository.env, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
            )

        run("init", "-q", "-b", "main", "--template=")
        run("add", "-f", ".")
        run("-c", "user.name=Audit Fixture", "-c", "user.email=audit@example.invalid",
            "commit", "-qm", "Stage 2 audit fixture")

        @contextmanager
        def acquire(_address, _limits):
            yield repository

        monkeypatch.setattr("repocheck.scanner.acquire_repository", acquire)
        return repository

    return build


@pytest.mark.parametrize(("rule_id", "line"), [
    pytest.param("SEC001", SK, id="sk"),
    pytest.param("SEC002", "AKIDStageTwoDemo1234567", id="akid-mixed-case"),
    pytest.param("SEC002", "AKIA" + "B" * 16, id="akia"),
    pytest.param("SEC002", "ASIA" + "C" * 16, id="asia"),
    pytest.param("SEC007", CLASSIC_PAT, id="classic-pat"),
    pytest.param("SEC007", FINE_PAT, id="fine-grained-pat"),
    pytest.param("SEC003", "Authorization: Bearer stage2.synthetic.value-123", id="bearer"),
    pytest.param("SEC004", "-----BEGIN OPENSSH PRIVATE KEY-----", id="pem"),
    pytest.param("SEC006", json.dumps({"password": FAKE_PASSWORD}), id="json-special-value"),
    pytest.param("SEC006", f"password: '{FAKE_PASSWORD}'", id="yaml-special-value"),
    pytest.param("SEC006", f"password = {FAKE_PASSWORD!r}", id="python-special-value"),
    pytest.param("SEC006", f"PASSWORD={FAKE_PASSWORD}", id="dotenv-special-value"),
])
def test_specialized_and_generic_secret_rules(rule_id, line):
    found = {item.id for item in rules.secret_matches(line)}
    assert rule_id in found


@pytest.mark.parametrize("line", [
    'api_key = "your_api_key"', 'password: "changeme"',
    'token = "${APP_TOKEN}"', "PASSWORD=<YOUR_PASSWORD>",
    'password: "replace_me"', 'token = "example-token"',
    'token = "{{ APP_TOKEN }}"', 'password = "********"',
], ids=["your-key", "changeme", "env-reference", "angle-template",
        "replace-me", "example", "jinja", "masked"])
def test_secret_placeholders_are_ignored(line):
    assert list(rules.secret_matches(line)) == []


def test_multiple_credentials_on_one_line(audit_tree):
    assignment = 'password="FakePasswordAlpha999"; token="LocalSyntheticBeta900"'
    audit_tree({"settings.py": f"{assignment}\n{SK} {SK}Z\n"})
    result, status = scan_repository(URL)
    assert status == 200
    findings = Counter((item.rule_id, item.line) for item in result.findings)
    assert findings[("SEC006", 1)] == 2
    assert findings[("SEC001", 2)] == 2


def test_pat_in_tracked_path_is_redacted_in_success_response(audit_tree, caplog):
    audit_tree({f"assets/archive-{CLASSIC_PAT}.ps1": "Write-Host demo\n",
                f"{FINE_PAT}/README.md": "# Sample\n",
                "settings.json": json.dumps({"password": FAKE_PASSWORD})})
    with caplog.at_level(logging.DEBUG):
        response = request("POST", "/api/v1/scans", json={"url": URL})
    assert response.status_code == 200
    assert {item["rule_id"] for item in response.json()["findings"]} >= {"WIN001"}
    assert response.json()["completeness"]["readmes"]
    for value in (CLASSIC_PAT, FINE_PAT, FAKE_PASSWORD):
        assert value not in response.text + caplog.text, "Synthetic value appeared in a public output"


def test_sensitive_error_input_is_not_echoed_or_logged(caplog):
    with caplog.at_level(logging.DEBUG):
        response = request("POST", "/api/v1/scans", json={"url": f"https://{CLASSIC_PAT}@github.com/a/b"})
        wrong_type = request("POST", "/api/v1/scans", json={"url": {"token": FINE_PAT}})
    assert response.status_code == wrong_type.status_code == 422
    assert CLASSIC_PAT not in response.text + caplog.text
    assert FINE_PAT not in wrong_type.text + caplog.text


def test_path_false_positive_controls_and_escaped_literals(audit_tree):
    audit_tree({
        "worker.py": "\n".join((
            'url = "https://example.invalid/home/developer/data"',
            r'windows = r"C:\Users\developer\data"',
            'mac = "/Users/developer/data"',
            'linux = "/home/developer/data"',
            r'pattern = re.compile(r"/home/developer/[a-z]+")',
        )),
        "settings.json": json.dumps({"target": r"D:\work\data"}),
        "notes.md": 'Example "/home/developer/data"\n',
    })
    report, status = scan_repository(URL)
    assert status == 200
    assert {(item.path, item.line, item.rule_id, item.severity) for item in report.findings} == {
        ("worker.py", 2, "PATH001", "medium"), ("worker.py", 3, "PATH003", "medium"),
        ("worker.py", 4, "PATH003", "medium"), ("settings.json", 1, "PATH002", "medium"),
        ("notes.md", 1, "PATH003", "info"),
    }


def test_path_beside_regex_is_still_detected(audit_tree):
    audit_tree({
        "worker.py": 'pattern = re.compile(r"\\d+"); data_dir = "/home/developer/data"\n'
                     'p = re.search(r"/home/demo/[a-z]+", text); destination = "/opt/project/data"\n',
        "worker.js": 'const p = new RegExp("/Users/demo/[a-z]+"); const dest = "/srv/service/data";\n',
    })
    report, status = scan_repository(URL)
    assert status == 200
    assert {(item.path, item.line, item.rule_id) for item in report.findings} == {
        ("worker.py", 1, "PATH003"), ("worker.py", 2, "PATH004"), ("worker.js", 1, "PATH004"),
    }


@pytest.mark.parametrize(("text", "expected"), [
    pytest.param("# MyProject\n\nInstall dependencies:\n\n    pip install -r requirements.txt\n\n"
                 "Run the application:\n\n    python app.py\n", ["installation", "startup"], id="review-example"),
    pytest.param("安装依赖：\n\n    pip install -r requirements.txt\n\n启动服务：\n\n    python app.py\n",
                 ["installation", "startup"], id="chinese-prose"),
    pytest.param("pip install .\npython -m example\n", ["installation", "startup"], id="commands-only"),
    pytest.param("```sh\ndocker compose up -d\n```\n", ["startup"], id="compose"),
    pytest.param("```bash\nnpm ci\nnpm run dev\n```\n", ["installation", "startup"], id="node"),
    pytest.param("# Installation\n## Configuration\n## Quick start\n",
                 ["installation", "configuration", "startup"], id="headings-are-hints"),
    pytest.param("# MyProject\nA tool for tracking events.\n", [], id="description-only"),
    pytest.param("# MyProject\n## Installation statistics\nThese figures describe our historical benchmark.\n"
                 "The report references dependencies and running totals.\n", [], id="irrelevant-keywords"),
])
def test_readme_instruction_clues(audit_tree, text, expected):
    audit_tree({"README.md": text})
    report, status = scan_repository(URL)
    assert status == 200
    assert report.completeness.readmes[0].sections == expected


def test_partial_status_reports_each_applied_limit(audit_tree):
    audit_tree({
        "README.md": "z" * 200,
        "app.py": "prefix" * 12 + "\n" + 'a="/home/user/data"\nb="/home/user/cache"\n',
        "small.txt": "test\n",
    })
    result, status = scan_repository(URL, Limits(file_bytes=150, text_candidates=1, line_chars=50, findings=1))
    assert status == 200 and result.status == "partial"
    assert result.coverage.skipped == {
        "file_size_limit": 1, "text_candidate_limit": 1, "line_limit": 1, "finding_limit": 1,
    }
    assert {warning.code for warning in result.warnings} == set(result.coverage.skipped)
    assert result.coverage.text_files_scanned == 1 and len(result.findings) == 1
    assert result.completeness.readmes[0].sections is None


def test_constrained_scan_prioritizes_config_manifests_and_source(audit_tree):
    files = {f"a-assets/item{number:02}.svg": "<svg></svg>\n" for number in range(20)}
    files |= {
        "z-service/.env.production": f"PASSWORD={FAKE_PASSWORD!r}",
        "z-service/config/settings.yaml": "token: 'SyntheticSettingsValue900'",
        "z-service/requirements.txt": "# local dependency at /opt/project/package\n",
        "z-service/src/handler.py": 'path = "/home/developer/cache"\n',
    }
    audit_tree(files)
    limits = Limits(text_candidates=4)
    first, status = scan_repository(URL, limits)
    second, _ = scan_repository(URL, limits)
    exclude = {"started_at", "finished_at"}
    assert first.model_dump(exclude=exclude) == second.model_dump(exclude=exclude)
    assert status == 200 and first.status == "partial"
    assert first.coverage.skipped["text_candidate_limit"] == 20
    assert {item.path for item in first.findings if item.line is not None} == set(files) - {
        name for name in files if name.startswith("a-assets/")
    }


def test_dotenv_template_marker_is_only_a_suffix(audit_tree):
    templates = (".env.example", ".env.sample", ".env.template", ".env.dist", ".env.production.example")
    active = (".env", ".env.local", ".env.production", ".env.example.production")
    audit_tree(dict.fromkeys(templates + active, "MODE=demo\n"))
    report, status = scan_repository(URL)
    assert status == 200
    assert {item.path for item in report.findings if item.rule_id == "SEC005"} == set(active)


def test_dotenv_template_contents_are_still_scanned(audit_tree):
    audit_tree({".env.production.example": f"API_KEY={SK}\n"})
    report, status = scan_repository(URL)
    assert status == 200 and report.status == "completed"
    assert {(item.rule_id, item.line) for item in report.findings} == {("SEC001", 1), ("SEC006", 1)}


@pytest.mark.parametrize("url", [
    "https://github.com./a/b", "https://gıthub.com/a/b", "https://github.com/a/b%2fissues",
    "https://github.com/a/b?proxy=https://proxy.example.invalid", "https://github.com\\a/b",
    "https://github.com/a/b\x00", "https://127.0.0.1/a/b",
], ids=["trailing-dot", "confusable", "encoded-slash", "query", "backslash", "nul", "loopback"])
def test_unapproved_urls_never_reach_clone(url, monkeypatch):
    acquire = Mock(side_effect=AssertionError("invalid input reached acquisition"))
    monkeypatch.setattr("repocheck.scanner.acquire_repository", acquire)
    response = request("POST", "/api/v1/scans", json={"url": url})
    assert response.status_code == 422
    acquire.assert_not_called()


def test_git_environment_and_request_proxy_are_isolated(monkeypatch):
    controls = {
        "http_proxy": "http://proxy.example.invalid",
        "HTTPS_PROXY": "http://proxy.example.invalid",
        "ALL_PROXY": "http://proxy.example.invalid",
        "NO_PROXY": "*",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "http.sslVerify",
        "GIT_CONFIG_VALUE_0": "false",
        "GIT_SSL_NO_VERIFY": "1",
        "GIT_EXEC_PATH": "untrusted-placeholder",
    }
    for name, value in controls.items():
        monkeypatch.setenv(name, value)
    popen = Mock(return_value=Mock(poll=Mock(return_value=128)))
    monkeypatch.setattr("repocheck.repository.subprocess.Popen", popen)
    response = request("POST", "/api/v1/scans", json={"url": URL, "proxy": "http://other.example.invalid"})
    assert response.status_code == 502
    args, kwargs = popen.call_args
    assert kwargs["env"].keys().isdisjoint(controls)
    assert kwargs["env"]["GIT_CONFIG_NOSYSTEM"] == "1"
    assert kwargs["env"]["GIT_ALLOW_PROTOCOL"] == "https"
    assert {"http.followRedirects=false", "http.sslVerify=true", f"{URL}.git"} <= set(args[0])
    assert not any("other.example.invalid" in arg for arg in args[0])


def test_nonregular_objects_never_reach_blob_reader(local_repository, monkeypatch):
    repository, _ = local_repository
    original = repository.blobs
    modes = []

    def inspect(entries, deadline):
        modes.extend(item.mode for item in entries)
        return original(entries, deadline)

    monkeypatch.setattr(repository, "blobs", inspect)
    result, status = scan_repository(URL)
    assert status == 200
    assert result.coverage.skipped["symlink"] == result.coverage.skipped["submodule"] == 1
    assert modes and set(modes) <= {b"100644", b"100755"}


def test_bad_blob_packet_returns_partial_with_fixed_warning(audit_tree, monkeypatch, caplog):
    repository = audit_tree({"README.md": "# Audit\n", "file.py": "value = 1\n"})
    original = repository._read

    def read(*args, **kwargs):
        if args[0] == "cat-file":
            return f"{CLASSIC_PAT}\n".encode()
        return original(*args, **kwargs)

    monkeypatch.setattr(repository, "_read", read)
    with caplog.at_level(logging.DEBUG):
        response = request("POST", "/api/v1/scans", json={"url": URL})
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "partial" and payload["coverage"]["files_read"] == 0
    assert payload["warnings"] == [
        {"code": "object_read_failed", "message": "Git returned unexpected blob data."},
    ]
    assert CLASSIC_PAT not in response.text + caplog.text


def test_scan_slot_is_released_on_exception(monkeypatch):
    real_scan = api.scan_repository

    def fail(_url):
        raise RuntimeError("Synthetic scan exception")

    with monkeypatch.context() as patch:
        patch.setattr(api, "scan_repository", fail)
        for _ in range(3):
            with pytest.raises(RuntimeError, match="Synthetic scan exception"):
                request("POST", "/api/v1/scans", json={"url": URL})
    assert api.scan_repository is real_scan
    assert request("POST", "/api/v1/scans", json={"url": "file:///not-allowed"}).status_code == 422


@pytest.mark.parametrize("limit", ["time", "disk"])
def test_abort_cleans_clone_directory_and_rejects_sampled_overshoot(limit, monkeypatch):
    paths = []
    process = Mock(poll=Mock(return_value=None))
    stop = Mock()

    def launch(_args, **kwargs):
        paths.append(kwargs["cwd"])
        return process

    observed = iter((0, 5))
    monkeypatch.setattr("repocheck.repository.subprocess.Popen", launch)
    monkeypatch.setattr("repocheck.repository._stop_process_tree", stop)
    monkeypatch.setattr("repocheck.repository._disk_usage", lambda *_args: next(observed))
    limits = Limits(clone_seconds=0) if limit == "time" else Limits(clone_bytes=4)
    expected = "clone_timeout" if limit == "time" else "clone_size_limit"
    with pytest.raises(RepositoryError, match="timed out|storage budget") as exc, acquire_repository(
        normalize_url(URL), limits,
    ):
        pytest.fail("An aborted clone must not be yielded")
    assert exc.value.code == expected
    stop.assert_called_once_with(process)
    assert paths and not paths[0].exists()
