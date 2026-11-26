from datetime import UTC, datetime

from repocheck.models import Finding, ScanResult
from repocheck.scanner import scan_repository
from repocheck.scoring import score_scan
from test_stage2_audit import audit_tree


URL = "https://github.com/example/project"
SHAPED = "sk-" + "9Vb4F73qeRTWv65swA031DXj"
ARTIFICIAL = "sk-" + "FixtureSyntheticOnly0123456789"
HEADER = "-----BEGIN PRIVATE KEY-----"


def test_synthetic_markers_do_not_exempt_adjacent_unknown_credentials(audit_tree):
    audit_tree({"tests/test_tokens.py": "\n".join((
        "import pytest",
        "@pytest.fixture",
        "def fake_credentials():",
        f'    return {{"private_marker": "{HEADER}", "api_key": "{ARTIFICIAL}", "unverified": "{SHAPED}"}}',
        "def test_wire():",
        '    assert authorization == "Bearer simulation_marker"',
        f'    assert response == "{SHAPED}"',
        f'    key = """{HEADER}',
        'RXhhbXBsZU9wYXF1ZUJvZHk=',
        '-----END PRIVATE KEY-----"""',
    ))})
    result, _ = scan_repository(URL)
    hits = [(f.line, f.rule_id, f.severity, f.disposition) for f in result.findings if f.rule_id != "SEC006"]
    assert (4, "SEC004", "info", "context_only") in hits
    assert (4, "SEC001", "info", "context_only") in hits
    assert (4, "SEC001", "high", "review") in hits
    assert (6, "SEC003", "info", "context_only") in hits
    assert (7, "SEC001", "high", "review") in hits
    assert (8, "SEC004", "high", "review") in hits
    assert SHAPED not in result.model_dump_json() and ARTIFICIAL not in result.model_dump_json()


def test_docs_and_rule_sentinels_require_explicit_context(audit_tree):
    placeholder = "sk-" + "replace-with-your-provider-key"
    audit_tree({
        "notes.md": f"Example only: {ARTIFICIAL}\nExample only: {SHAPED}\n",
        "config.example.json": f'{{"api_key": "{placeholder}"}}\n',
        "script.py": f'clean = data.replace(b"{placeholder}", b"PLACEHOLDER")\n'
                     f'pattern = re.compile(r"^{SHAPED}[a-z]")\n'
                     f'key = "{ARTIFICIAL}"\n',
    })
    result, _ = scan_repository(URL)
    hits = {(f.path, f.line, f.severity, f.context) for f in result.findings if f.rule_id == "SEC001"}
    assert hits == {
        ("notes.md", 1, "info", "documentation"), ("notes.md", 2, "high", None),
        ("config.example.json", 1, "info", "documentation"),
        ("script.py", 1, "info", "rule_definition"), ("script.py", 2, "high", None),
        ("script.py", 3, "high", None),
    }


def test_failure_logs_keep_credential_shapes_without_exempting_other_tokens(audit_tree):
    audit_tree({"validation.txt": "===== FAILURES =====\n"
                                 f"E   saw {ARTIFICIAL}\n"
                                 f"E   saw {SHAPED}\n"
                                 f"      '{ARTIFICIAL}' is contained here:\n"})
    result, _ = scan_repository(URL)
    assert [(f.line, f.severity, f.context) for f in result.findings] == [
        (2, "info", "synthetic_test"), (3, "high", None), (4, "info", "synthetic_test"),
    ]


def test_rejection_data_does_not_hide_actual_filesystem_access(audit_tree):
    audit_tree({"tests/test_upload.py": "\n".join((
        "import pytest",
        '@pytest.mark.parametrize("name", [r"C:\\escape\\sample.png"])',
        "def test_bad_upload(name, make_checkout):",
        '    assert submit(name).status_code == 400',
        "    with pytest.raises(ValueError):",
        '        validate_name("D:/invalid/sample.txt")',
        '    make_checkout({"client.py": \'data = "/home/fixture/input"\\n\'})',
        '    with open("/home/developer/input.csv") as stream:',
        "        assert stream.read()",
        "def test_real_upload(make_checkout):",
        '    make_checkout({"client.py": "/home/developer/required"})',
    ))})
    result, _ = scan_repository(URL)
    hits = {(f.line, f.severity, f.context, f.disposition) for f in result.findings}
    assert hits == {
        (2, "info", "test_fixture", "context_only"), (6, "info", "test_fixture", "context_only"),
        (7, "info", "test_fixture", "context_only"), (8, "medium", "runtime", "actionable"),
        (11, "medium", None, "review"),
    }


def test_container_mount_and_windows_default_keep_host_bindings_visible(audit_tree):
    audit_tree({
        "Dockerfile": "FROM scratch\nENV TMPDIR=/tmp/cache\nRUN install -d /tmp/cache\n"
                      "COPY /tmp/cache /data\nFROM scratch\nRUN mkdir /tmp/cache\n",
        "compose.yaml": "services:\n  app:\n    tmpfs:\n      - /tmp/cache:rw\n"
                        "    volumes:\n      - /home/developer/data:/data\n",
        "process.py": 'if os.name == "nt":\n    system = os.environ.get("SystemRoot", r"C:\\Windows")\n'
                      'else:\n    config = open("/etc/service/config.ini")\n',
    })
    result, _ = scan_repository(URL)
    hits = {(f.path, f.line, f.severity, f.context) for f in result.findings}
    assert hits == {
        ("Dockerfile", 2, "info", "container"), ("Dockerfile", 3, "info", "container"),
        ("Dockerfile", 4, "medium", None), ("Dockerfile", 6, "medium", None),
        ("compose.yaml", 4, "info", "container"), ("compose.yaml", 6, "medium", None),
        ("process.py", 2, "medium", "platform_fallback"), ("process.py", 4, "medium", "runtime"),
    }


def test_source_generators_need_a_fixture_sink(audit_tree):
    audit_tree({
        "tests/generate.py": '"""Synthetic QA tree."""\nfrom tempfile import TemporaryDirectory\n'
                             'root = TemporaryDirectory()\n'
                             'files = {"app.py": \'data = "/opt/fixture/input"\\n\'}\n'
                             'unrelated = {"live.py": \'data = "/opt/service/runtime"\\n\'}\n'
                             'for name, payload in files.items():\n    path.write_text(payload)\n',
        "tests/test_generated.py": 'def test_scanner(make_fixture):\n'
                                  '    files = {"one.py": \'data = "/home/fixture/data"\\n\'}\n'
                                  '    files |= {"two.py": \'data = "C:/fixture/data"\\n\'}\n'
                                  '    make_fixture(files)\n',
    })
    result, _ = scan_repository(URL)
    assert {(f.path, f.line, f.severity) for f in result.findings} == {
        ("tests/generate.py", 4, "info"), ("tests/generate.py", 5, "medium"),
        ("tests/test_generated.py", 2, "info"), ("tests/test_generated.py", 3, "info"),
    }


def test_scoring_eligibility_is_independent_of_severity():
    now = datetime.now(UTC)
    report = ScanResult(status="completed", started_at=now, finished_at=now, findings=[
        Finding(rule_id="SEC001", path="tokens.py", category="sensitive_information", severity="high",
                certainty="suspected", disposition="context_only", evidence="masked", message="fixture"),
        Finding(rule_id="PATH002", path="sample.py", category="hardcoded_path", severity="medium",
                certainty="suspected", disposition="context_only", evidence="masked", message="fixture"),
    ])
    score = score_scan(report)
    assert score.dimensions[3].score == 20 and score.dimensions[4].score == 25
    for finding in report.findings:
        finding.disposition = "review"
    score = score_scan(report)
    assert score.dimensions[3].score == 16 and score.dimensions[4].score == 5
