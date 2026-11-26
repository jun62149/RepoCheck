from datetime import UTC, datetime

import pytest

from repocheck.models import Completeness, Finding, ProjectFile, Readme, ScanResult
from repocheck.risks import summarize_risks
from repocheck.scoring import score_scan
from test_api import request


@pytest.fixture
def ready_report():
    now = datetime.now(UTC)
    return ScanResult(
        status="completed", started_at=now, finished_at=now, commit_sha="a" * 40,
        completeness=Completeness(
            readmes=[Readme(path="README.md", sections=["installation", "configuration", "startup"])],
            dependency_manifests=[ProjectFile(path="pyproject.toml", kind="python", rule_id="INV003")],
            startup_entries=[ProjectFile(path="app.py", kind="python", rule_id="INV004")],
        ),
    )


def finding(rule, severity, category, path="demo.py"):
    return Finding(category=category, severity=severity, certainty="suspected", path=path, rule_id=rule,
                   line=1, evidence="[REDACTED]", message="Static finding")


def test_normal_project_scoring_has_explainable_dimensions(ready_report):
    score = score_scan(ready_report)
    assert score.total == score.maximum == 100
    assert score.grade == "good" and score.score_version == "1.1"
    assert [item.maximum for item in score.dimensions] == [20, 15, 20, 20, 25]
    for item in score.dimensions:
        assert 0 <= item.score <= item.maximum
        assert item.score == sum(reason.points for reason in item.reasons)
        assert len({reason.code for reason in item.reasons}) == len(item.reasons)


def test_missing_readme_is_an_evidence_gap(ready_report):
    ready_report.completeness.readmes.clear()
    score = score_scan(ready_report)
    assert score.total == 74
    assert score.dimensions[0].score == 0
    assert all(reason.kind == "missing" for reason in score.dimensions[0].reasons)


def test_missing_entry_keeps_documented_startup_credit(ready_report):
    ready_report.completeness.startup_entries.clear()
    score = score_scan(ready_report)
    assert score.total == 86
    assert score.dimensions[2].score == 6


def test_unidentified_runtime_does_not_fail_dependency_dimension(ready_report):
    ready_report.completeness = Completeness()
    score = score_scan(ready_report)
    assert score.dimensions[1].score == 15
    assert score.dimensions[1].reasons[0].kind == "not_applicable"


def test_identified_runtime_without_manifest_marks_missing(ready_report):
    ready_report.completeness.dependency_manifests.clear()
    score = score_scan(ready_report)
    assert score.dimensions[1].score == 0
    assert score.dimensions[1].reasons[0].kind == "missing"


def test_repeat_credentials_have_bounded_significant_impact(ready_report):
    high = finding("SEC007", "high", "sensitive_information")
    ready_report.findings = [high]
    one = score_scan(ready_report)
    assert one.total == 80
    assert one.dimensions[-1].score == 5
    ready_report.findings = [high] * 100
    assert score_scan(ready_report) == one
    ready_report.findings.append(finding("SEC005", "medium", "sensitive_information", ".env"))
    assert score_scan(ready_report).dimensions[-1].score == 0


def test_windows_and_portable_entries_coexist(ready_report):
    ready_report.findings = [finding("WIN001", "low", "windows_script", "setup.ps1")]
    assert score_scan(ready_report).dimensions[3].score == 16
    ready_report.completeness.startup_entries.append(ProjectFile(path="start.sh", kind="posix_shell",
                                                                 rule_id="INV004"))
    assert score_scan(ready_report).dimensions[3].score == 20


def test_path_penalty_ignores_examples_and_caps_business_path_rules(ready_report):
    ready_report.findings = [finding("PATH003", "info", "hardcoded_path", "README.md")]
    assert score_scan(ready_report).dimensions[3].score == 20
    ready_report.findings.extend(finding(f"PATH{index:03}", "medium", "hardcoded_path")
                                 for index in range(1, 5))
    assert score_scan(ready_report).dimensions[3].score == 8


def test_partial_does_not_emit_normal_grade_or_full_security(ready_report):
    ready_report.status = "partial"
    score = score_scan(ready_report)
    assert (score.total, score.grade, score.confidence) == (90, "provisional", "provisional")
    assert score.dimensions[-1].score == 15


def test_failed_scan_has_no_score_and_no_summary(ready_report):
    ready_report.status = "failed"
    assert score_scan(ready_report) is None
    assert summarize_risks(ready_report) is None
    data = request("POST", "/api/v1/scans", json={"url": "file:///invalid"}).json()
    assert data["score"] is data["risk_summary"] is data["report_id"] is None


def test_score_and_summary_are_deterministic_and_bounded(ready_report):
    findings = [finding("SEC007", "high", "sensitive_information", "[REDACTED]"),
                finding("PATH003", "medium", "hardcoded_path"),
                finding("PATH003", "info", "hardcoded_path", "README.md")]
    ready_report.findings = findings
    ready_report.coverage.skipped["finding_limit"] = 2
    expected = score_scan(ready_report)
    summary = summarize_risks(ready_report)
    ready_report.findings = list(reversed(findings))
    assert score_scan(ready_report) == expected
    assert summarize_risks(ready_report) == summary
    assert summary.by_severity == {"high": 1, "medium": 1, "low": 0, "info": 1}
    assert summary.by_rule == {"PATH003": 2, "SEC007": 1}
    assert summary.by_category["hardcoded_path"] == 2
    assert summary.affected_files == 3 and summary.affected_files_lower_bound and summary.truncated
    assert summary.major_findings[0].rule_id == "SEC007"
    assert len(summary.recommendations) == 2


def test_scan_enriches_existing_api(local_repository):
    response = request("POST", "/api/v1/scans", json={"url": "https://github.com/example/project"})
    data = response.json()
    assert response.status_code == 200
    assert data["commit_sha"] == local_repository[1] and data["coverage"]["files_read"] > 0
    assert data["score"]["confidence"] == "provisional"
    assert data["risk_summary"]["total"] == len(data["findings"])
    assert data["report_id"]
