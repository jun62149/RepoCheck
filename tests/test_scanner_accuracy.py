import time
from collections import Counter

import pytest

from repocheck.scanner import scan_repository
from repocheck.scoring import score_scan
from test_stage2_audit import audit_tree


URL = "https://github.com/example/project"
SYNTHETIC_PASSWORD = "AccuracyFixture9$Only"
SYNTHETIC_SK = "sk-" + "AccuracyFixtureOnly" + "0" * 12


def test_python_expressions_do_not_count_as_literal_credentials(audit_tree):
    audit_tree({"app/rag/bm25.py": "\n".join((
        "token = raw.strip().lower()",
        "token = tokenizer.encode(text)",
        'token = os.getenv("API_TOKEN")',
        "token = response.access_token",
        "password = settings.password",
        "api_key = config.api_key",
        'token = "part" + suffix',
        'password = f"static{suffix}"',
        'config = {"password": settings.password}',
        f"password = {SYNTHETIC_PASSWORD!r}",
        f'body = {{"client_secret": {SYNTHETIC_PASSWORD!r}}}',
    ))})
    report, _ = scan_repository(URL)
    findings = [item for item in report.findings if item.rule_id == "SEC006"]
    assert [(item.line, item.severity) for item in findings] == [(10, "high"), (11, "high")]
    assert SYNTHETIC_PASSWORD not in report.model_dump_json()


def test_weak_literals_are_not_promoted_and_templates_are_ignored(audit_tree):
    audit_tree({"worker.py": 'token = "normalized"\n'
                             'api_key = "your_api_key"\n'
                             'password = "$' '{PASSWORD}"\n',
                "settings.json": '{"api_key": "INTEGRATION_API_KEY"}\n'})
    report, _ = scan_repository(URL)
    assert {(f.path, f.line, f.severity, f.model_dump().get("confidence")) for f in report.findings} == {
        ("worker.py", 1, "low", "low"), ("settings.json", 1, "low", "low"),
    }
    assert score_scan(report).dimensions[-1].score == 25


def test_non_python_value_boundaries_preserve_literals_and_ignore_expressions(audit_tree):
    audit_tree({
        "service.js": 'token = user.accessToken;\napi_key = process.env.APP_KEY;\n'
                      'password = "longprefix" + suffix;\n'
                      f'password = {SYNTHETIC_PASSWORD!r};\n',
        "settings.yaml": f'password: {SYNTHETIC_PASSWORD!r}\n',
        ".env": f'PASSWORD={SYNTHETIC_PASSWORD}\nPASSWORD=$APP_SECRET\n',
    })
    report, _ = scan_repository(URL)
    hits = {(f.path, f.line, f.severity) for f in report.findings if f.rule_id == "SEC006"}
    assert hits == {("service.js", 4, "high"), ("settings.yaml", 1, "high"), (".env", 1, "high")}


def test_python_docs_and_cli_help_are_information_with_code_on_same_line(audit_tree):
    audit_tree({"scripts/verify_consistency.py": "\n".join((
        'r"""Usage:',
        r'  python verify_consistency.py --legacy-root C:\path\to\legacy',
        r'    --legacy-db-src C:\path\to\stock_system.db',
        '"""',
        'class Tool:',
        '    """Run with /home/example/class."""',
        '    def run(self):',
        '        """示例 /home/example/function."""',
        '        folder = "/home/developer/live"  # 示例 D:/help/work',
        'parser.add_argument("路径", help="例 C:/help/data", default="E:/host/data")',
    ))})
    report, _ = scan_repository(URL)
    hits = {(f.line, f.rule_id, f.severity) for f in report.findings}
    assert hits == {(2, "PATH002", "info"), (3, "PATH002", "info"), (6, "PATH003", "info"),
                    (8, "PATH003", "info"), (9, "PATH003", "medium"), (9, "PATH002", "info"),
                    (10, "PATH002", "medium")}


def test_negative_test_fixture_and_real_test_dependency_are_distinct(audit_tree):
    audit_tree({"tests/unit/test_prediction.py": "\n".join((
        "def test_missing_model(monkeypatch):",
        '    fake = Path("C:/definitely/missing/reg.pkl")',
        '    monkeypatch.setattr(Config, "MODEL_PATH", fake)',
        '    with pytest.raises(ModelUnavailable):',
        '        predict()',
        "def test_developer_data(monkeypatch):",
        '    required = Path("/home/developer/data.csv")',
        '    monkeypatch.setattr(Config, "DATA_PATH", required)',
        '    assert required.read_text()',
    ))})
    report, _ = scan_repository(URL)
    assert {(f.line, f.rule_id, f.severity) for f in report.findings} == {
        (2, "PATH002", "info"), (7, "PATH003", "medium"),
    }
    assert score_scan(report).dimensions[3].score == 16


def test_container_conventions_preserve_unknown_host_path_risk(audit_tree):
    content = (
        'FROM python:3.12-slim-bookworm\n'
        'RUN apt-get update && \\\n'
        '    rm -rf /var/lib/apt/lists/* /etc/apt/sources.list.d/*.list\n'
        'COPY /opt/developer/worktree/data /app/data\n'
    )
    audit_tree({"docker/Dockerfile.gpu": content, "worker.py": 'apt_file = "/etc/apt/sources.list"\n'})
    report, _ = scan_repository(URL)
    assert {(f.path, f.line, f.severity) for f in report.findings} == {
        ("docker/Dockerfile.gpu", 3, "info"), ("docker/Dockerfile.gpu", 4, "medium"),
        ("worker.py", 1, "medium"),
    }


def test_python_parse_failure_keeps_text_scanning_and_reports_limit(audit_tree):
    audit_tree({"broken.py": 'if:\n'
                             'token = response.access_token\n'
                             f'password = {SYNTHETIC_PASSWORD!r}\n'
                             'data = "/home/developer/data"\n'
                             f'# {SYNTHETIC_SK}\n'})
    report, _ = scan_repository(URL)
    assert "python_context_unavailable" in {notice.code for notice in report.warnings}
    assert {(f.rule_id, f.line, f.severity) for f in report.findings} == {
        ("SEC006", 3, "low"), ("PATH003", 4, "medium"), ("SEC001", 5, "high"),
    }
    assert report.coverage.text_files_scanned == 1


def test_specialized_credentials_still_detected_in_documentation_and_comments(audit_tree):
    audit_tree({
        "tests/test_example.py": f'"""A credential {SYNTHETIC_SK}."""\n# {SYNTHETIC_SK}\n',
        "notes.md": f'# A note\nAn example contains {SYNTHETIC_SK}.\n',
    })
    report, _ = scan_repository(URL)
    assert {(f.path, f.line, f.severity) for f in report.findings if f.rule_id == "SEC001"} == {
        ("tests/test_example.py", 1, "high"), ("tests/test_example.py", 2, "high"), ("notes.md", 2, "high"),
    }
    assert SYNTHETIC_SK not in report.model_dump_json()


@pytest.mark.parametrize("ending", ["\n", "\r\n"], ids=["lf", "crlf"])
@pytest.mark.parametrize("bom", ["", "\ufeff"], ids=["utf8", "utf8-bom"])
def test_finding_positions_correspond_to_unfiltered_git_blob(audit_tree, ending, bom):
    lines = [
        'r"""用法',
        r'    powershell -File check.ps1 -Root C:\path\to\example',
        '"""',
        r'说明 = "中文"; pattern = re.compile(r"/home/regex/[a-z]+"); root = r"D:\\runtime\\data"',
        f'password = ({SYNTHETIC_PASSWORD!r}',
        ')',
        'finally_label = "not code context"',
    ]
    source = bom + ending.join(lines) + ending
    repo = audit_tree({".gitattributes": "runner.py -text\n", "runner.py": source})
    report, _ = scan_repository(URL)
    raw = repo._read("cat-file", "blob", f"{report.commit_sha}:runner.py", deadline=time.monotonic() + 5)
    assert raw == source.encode("utf-8")
    findings = Counter((item.rule_id, item.line, item.severity) for item in report.findings)
    assert findings == Counter({("PATH002", 2, "info"): 1, ("PATH002", 4, "medium"): 1,
                                ("SEC006", 5, "high"): 1})
    assert raw.decode("utf-8-sig").split("\n")[3].rstrip("\r") == lines[3]
