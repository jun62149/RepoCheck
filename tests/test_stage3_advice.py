import asyncio
import json
from dataclasses import replace

import httpx
import pytest

from repocheck import api
from repocheck.advice import AISettings, AdviceError, AdviceSnapshots, generate_advice
from test_api import request


FAKE_PROVIDER_KEY = "synthetic-provider-credential-only"
MODEL = AISettings("https://provider.example.invalid/v1/chat/completions", FAKE_PROVIDER_KEY, "fixture", 1)
VALID = {
    "summary": "存在需要人工确认的静态线索。",
    "actions": [{"priority": 2, "title": "核对启动入口", "detail": "检查已识别入口。"},
                {"priority": 1, "title": "检查凭据", "detail": "由仓库维护者确认。"}],
    "preparation": ["选择目标运行环境。"], "manual_checks": ["人工确认配置。"],
}


def model_response(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def call(handler):
    return asyncio.run(generate_advice(MODEL, '{"scan_status":"partial"}', httpx.MockTransport(handler)))


def test_missing_key_disables_advice_but_scan_still_returns_score(monkeypatch, local_repository):
    monkeypatch.setenv("AI_ENABLED", "true")
    monkeypatch.delenv("AI_API_KEY", raising=False)
    scan = request("POST", "/api/v1/scans", json={"url": "https://github.com/example/project"}).json()
    reply = request("POST", "/api/v1/advice", json={"report_id": scan["report_id"]})
    assert scan["score"]["total"] >= 0 and scan["risk_summary"]["recommendations"]
    assert reply.status_code == 503 and reply.json()["error"]["code"] == "ai_unconfigured"


def test_mock_model_accepts_valid_structured_output():
    settings_cases = (
        MODEL,
        replace(MODEL, model="deepseek-v4.1-flash"),
        replace(MODEL, endpoint="https://maas.qianwenaiapi.com/compatible-mode/v1/chat/completions"),
    )

    def upstream(request):
        assert str(request.url) == settings.endpoint
        assert request.headers["Authorization"] == f"Bearer {FAKE_PROVIDER_KEY}"
        payload = json.loads(request.read())
        assert payload["model"] == settings.model
        assert payload["max_tokens"] == 900
        assert payload["response_format"] == {"type": "json_object"}
        assert "enable_thinking" not in payload
        assert "不可信" in payload["messages"][0]["content"]
        assert not ({"tools", "tool_choice"} & payload.keys())
        return model_response(json.dumps(VALID))

    for settings in settings_cases:
        result = asyncio.run(generate_advice(settings, "{}", httpx.MockTransport(upstream)))
        assert [action.priority for action in result.actions] == [1, 2]


def test_qwen_deepseek_flash_uses_bounded_strict_json():
    settings = AISettings("https://maas.qianwenaiapi.com/compatible-mode/v1/chat/completions",
                          FAKE_PROVIDER_KEY, "deepseek-v4.1-flash", 1)

    def upstream(request):
        payload = json.loads(request.read())
        assert payload["max_tokens"] == 900
        if payload.get("enable_thinking") is not False:
            return httpx.Response(200, json={"choices": [{
                "finish_reason": "length", "message": {"content": '{"summary":'},
            }]})
        response_format = payload["response_format"]
        if response_format["type"] == "json_object":
            return model_response(json.dumps(VALID | {"actions": [VALID["actions"][0] | {"priority": 4}]}))
        assert response_format["type"] == "json_schema"
        schema = response_format["json_schema"]
        assert schema["strict"] is True
        priority = schema["schema"]["$defs"]["AdviceAction"]["properties"]["priority"]
        assert priority["type"] == "integer" and priority["enum"] == [1, 2, 3]
        return model_response(json.dumps(VALID))

    result = asyncio.run(generate_advice(settings, "{}", httpx.MockTransport(upstream)))
    assert result.summary == VALID["summary"]


@pytest.mark.parametrize("content", [
    "not JSON",
    json.dumps(VALID | {"score": 100}),
    json.dumps(VALID | {"summary": "长" * 501}),
    json.dumps(VALID | {"summary": FAKE_PROVIDER_KEY}),
], ids=["invalid-json", "objective-score-field", "too-long", "credential-echo"])
def test_untrusted_model_fields_are_rejected(content):
    with pytest.raises(AdviceError) as error:
        call(lambda request: model_response(content))
    assert error.value.code == "ai_invalid_response"


def test_model_timeout_is_structured():
    def upstream(request):
        raise httpx.ReadTimeout("Synthetic network timeout")

    with pytest.raises(AdviceError) as error:
        call(upstream)
    assert error.value.status == 504 and error.value.code == "ai_timeout"


def test_large_provider_envelope_is_rejected():
    with pytest.raises(AdviceError) as error:
        call(lambda request: httpx.Response(200, content=b"x" * (64 * 1024 + 1)))
    assert error.value.code == "ai_invalid_response"


@pytest.mark.parametrize("status", [302, 429, 500])
def test_provider_errors_never_return_upstream_body(status):
    with pytest.raises(AdviceError) as error:
        call(lambda request: httpx.Response(status, text=FAKE_PROVIDER_KEY,
                                           headers={"location": "https://example.invalid"}))
    assert error.value.code == "ai_upstream_error"
    assert FAKE_PROVIDER_KEY not in str(error.value)


def test_advice_uses_only_server_snapshot_and_keeps_score(monkeypatch, local_repository, fake_values):
    monkeypatch.setattr(api, "snapshots", AdviceSnapshots())
    monkeypatch.setattr(AISettings, "from_environment", lambda: MODEL)
    scan = request("POST", "/api/v1/scans", json={"url": "https://github.com/example/project"}).json()

    async def mock_advice(settings, snapshot):
        assert settings is MODEL
        assert all(value not in snapshot for value in fake_values.values())
        assert all(value not in snapshot for value in ("README.md", "app.py", ".env.production", "example/project"))
        assert json.loads(snapshot)["score"] == scan["score"]
        return await generate_advice(settings, snapshot, httpx.MockTransport(
            lambda request: model_response(json.dumps(VALID)),
        ))

    monkeypatch.setattr(api, "generate_advice", mock_advice)
    forged = request("POST", "/api/v1/advice", json={
        "report_id": scan["report_id"], "score": 100, "base_url": "https://example.invalid",
    })
    assert forged.status_code == 422
    reply = request("POST", "/api/v1/advice", json={"report_id": scan["report_id"]})
    assert reply.status_code == 200 and reply.json()["status"] == "generated"
    assert "score" not in reply.json()["advice"]
    assert api.snapshots.get(scan["report_id"]) is not None


def test_snapshot_expiry_and_capacity():
    snapshots = AdviceSnapshots(capacity=1)
    old = snapshots.save("first")
    new = snapshots.save("second")
    assert snapshots.get(old) is None and snapshots.get(new) == "second"
    short = AdviceSnapshots(lifetime=0)
    assert short.get(short.save("expired")) is None
