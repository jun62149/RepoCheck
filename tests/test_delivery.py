from test_api import request


def test_scan_identifies_rule_versions_independently_of_advice_reference(local_repository):
    response = request("POST", "/api/v1/scans", json={"url": "https://github.com/example/project"})
    result = response.json()
    assert response.status_code == 200
    assert result["commit_sha"] == local_repository[1]
    assert result["scan_rule_version"] == "2.0"
    assert result["score"]["score_version"] == "1.0"
    assert result["report_id"] not in (result["commit_sha"], result["scan_rule_version"])
