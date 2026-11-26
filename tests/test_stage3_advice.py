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


def rejected_mode():
    return httpx.Response(400, json={"error": {"code": "unsupported_parameter", "param": "response_format"}})


def call(handler, settings=MODEL):
    return asyncio.run(generate_advice(settings, '{"scan_status":"partial"}', httpx.MockTransport(handler)))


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
        assert payload["max_tokens"] == 2048
        assert payload["response_format"]["type"] == "json_schema"
        assert payload["response_format"]["json_schema"]["strict"] is True
        assert "enable_thinking" not in payload
        assert "不可信" in payload["messages"][0]["content"]
        assert not ({"tools", "tool_choice"} & payload.keys())
        return model_response(json.dumps(VALID))

    for settings in settings_cases:
        result = call(upstream, settings)
        assert [action.priority for action in result.actions] == [1, 2]


def test_qwen_deepseek_flash_uses_bounded_strict_json():
    settings = AISettings("https://maas.qianwenaiapi.com/compatible-mode/v1/chat/completions",
                          FAKE_PROVIDER_KEY, "deepseek-v4.1-flash", 1)

    def upstream(request):
        payload = json.loads(request.read())
        assert payload["max_tokens"] == 2048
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


@pytest.mark.parametrize(("expected", "status"), [
    (["json_schema", "json_object"], 400),
    (["json_schema", "json_object", "text"], 422),
])
def test_auto_falls_back_only_on_unsupported_response_mode(expected, status):
    attempts = []

    def upstream(request):
        payload = json.loads(request.content)
        mode = payload.get("response_format", {}).get("type", "text")
        attempts.append(mode)
        assert str(request.url) == MODEL.endpoint
        assert payload["model"] == MODEL.model and payload["max_tokens"] == 2048
        assert json.loads(payload["messages"][1]["content"]) == {"scan_status": "partial"}
        if mode == expected[-1]:
            return model_response(json.dumps(VALID))
        return httpx.Response(status, json={"error": {
            "message": f"This model does not support {mode}", "type": "invalid_request_error",
        }})

    assert call(upstream).summary == VALID["summary"]
    assert attempts == expected


def test_explicit_response_mode_never_switches():
    attempts = []

    def upstream(request):
        attempts.append(json.loads(request.content)["response_format"]["type"])
        return rejected_mode()

    with pytest.raises(AdviceError) as error:
        call(upstream, replace(MODEL, response_mode="json_schema"))
    assert error.value.code == "ai_response_mode_unsupported"
    assert attempts == ["json_schema"]


@pytest.mark.parametrize("fence", ["```json", "```"], ids=["json-tagged", "unlabelled"])
def test_single_markdown_json_block_is_accepted_in_text_mode(fence):
    def upstream(request):
        assert "response_format" not in json.loads(request.content)
        return model_response(f"{fence}\n{json.dumps(VALID)}\n```")

    assert call(upstream, replace(MODEL, response_mode="text")).summary == VALID["summary"]


@pytest.mark.parametrize("suffix", ["\nextra text", "\n```json\n{}\n```"])
def test_code_fence_with_additional_output_is_rejected(suffix):
    content = f"```json\n{json.dumps(VALID)}\n```{suffix}"
    with pytest.raises(AdviceError) as error:
        call(lambda _: model_response(content), replace(MODEL, response_mode="text"))
    assert error.value.code == "ai_invalid_response"


def test_reasoning_truncation_reports_failure_without_format_retry():
    attempts = []

    def upstream(request):
        attempts.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "length",
            "message": {"reasoning_content": "synthetic reasoning", "content": None},
        }]})

    with pytest.raises(AdviceError) as error:
        call(upstream, replace(MODEL, thinking="true", max_tokens=512))
    assert error.value.code == "ai_truncated"
    assert len(attempts) == 1
    assert attempts[0]["enable_thinking"] is True and attempts[0]["max_tokens"] == 512


@pytest.mark.parametrize("priority", [4, 1.0, True, "1"])
def test_invalid_priorities_are_never_coerced_or_retried(priority):
    attempts = []

    def upstream(request):
        attempts.append(request)
        content = VALID | {"actions": [VALID["actions"][0] | {"priority": priority}]}
        return model_response(json.dumps(content))

    with pytest.raises(AdviceError) as error:
        call(upstream)
    assert error.value.code == "ai_invalid_response" and len(attempts) == 1


def test_unsupported_thinking_parameter_is_omitted_on_same_mode():
    attempts = []

    def upstream(request):
        payload = json.loads(request.content)
        assert payload["response_format"]["type"] == "json_object"
        attempts.append(payload.get("enable_thinking"))
        if "enable_thinking" in payload:
            return httpx.Response(400, json={"error": {"message": "Unknown parameter: 'enable_thinking'."}})
        return model_response(json.dumps(VALID))

    settings = replace(MODEL, response_mode="json_object", thinking="false")
    assert call(upstream, settings).summary == VALID["summary"]
    assert attempts == [False, None]


@pytest.mark.parametrize(("status", "info", "code"), [
    (401, {"param": "response_format", "code": "unsupported_parameter"}, "ai_auth_failed"),
    (429, {"code": "insufficient_quota"}, "ai_billing_required"),
    (429, {}, "ai_rate_limited"),
    (402, {}, "ai_billing_required"),
    (404, {"code": "model_not_found"}, "ai_model_not_found"),
    (404, {}, "ai_bad_base_url"),
    (400, {"param": "max_tokens", "code": "invalid_value"}, "ai_upstream_error"),
    (400, {"message": "Unsupported 'json_schema' keyword: example"}, "ai_upstream_error"),
    (400, {"message": "Unsupported parameter: response_format.json_schema.strict"}, "ai_upstream_error"),
])
def test_non_capability_errors_never_trigger_fallback(status, info, code):
    attempts = []

    def upstream(request):
        attempts.append(request)
        return httpx.Response(status, json={"error": {"detail": FAKE_PROVIDER_KEY} | info})

    with pytest.raises(AdviceError) as error:
        call(upstream)
    assert error.value.code == code and len(attempts) == 1
    assert FAKE_PROVIDER_KEY not in str(error.value)


def test_connection_error_uses_one_attempt():
    attempts = []

    def upstream(request):
        attempts.append(request)
        raise httpx.ConnectError(FAKE_PROVIDER_KEY)

    with pytest.raises(AdviceError) as error:
        call(upstream)
    assert error.value.code == "ai_network_error" and len(attempts) == 1
    assert FAKE_PROVIDER_KEY not in str(error.value)


def test_three_request_budget_is_shared_by_thinking_and_response_modes():
    attempts = []

    def upstream(request):
        payload = json.loads(request.content)
        attempts.append((payload["response_format"]["type"], "enable_thinking" in payload))
        if "enable_thinking" in payload:
            return httpx.Response(422, json={"error": {"code": "extra_forbidden", "param": "enable_thinking"}})
        return rejected_mode()

    with pytest.raises(AdviceError) as error:
        call(upstream, replace(MODEL, thinking="true"))
    assert error.value.code == "ai_response_mode_unsupported"
    assert attempts == [("json_schema", True), ("json_schema", False), ("json_object", False)]


def test_all_attempts_share_one_timeout_budget():
    modes = []

    async def upstream(request):
        mode = json.loads(request.content)["response_format"]["type"]
        modes.append(mode)
        await asyncio.sleep(0.25)
        return rejected_mode() if mode == "json_schema" else model_response(json.dumps(VALID))

    with pytest.raises(AdviceError) as error:
        call(upstream, replace(MODEL, timeout=0.4))
    assert error.value.code == "ai_timeout"
    assert modes == ["json_schema", "json_object"]


@pytest.mark.parametrize("mode", ["json_schema", "json_object", "text"])
@pytest.mark.parametrize("secret", [FAKE_PROVIDER_KEY, "sk-" + "testfixture" * 3])
def test_all_output_modes_reject_sensitive_content(mode, secret):
    content = json.dumps(VALID | {"summary": secret})
    with pytest.raises(AdviceError) as error:
        call(lambda _: model_response(content), replace(MODEL, response_mode=mode))
    assert error.value.code == "ai_invalid_response"
    assert secret not in str(error.value)


@pytest.mark.parametrize(("name", "value", "code"), [
    ("AI_BASE_URL", "https://provider.example.invalid/v1/chat/completions", "ai_bad_base_url"),
    ("AI_RESPONSE_MODE", "unsupported", "ai_invalid_config"),
    ("AI_ENABLE_THINKING", "unsupported", "ai_invalid_config"),
    ("AI_MAX_TOKENS", "255", "ai_invalid_config"),
    ("AI_MAX_TOKENS", "8193", "ai_invalid_config"),
])
def test_invalid_configuration_has_a_safe_diagnostic(monkeypatch, name, value, code):
    for setting, default in {
        "AI_ENABLED": "true", "AI_BASE_URL": "https://provider.example.invalid/v1", "AI_MODEL": MODEL.model,
        "AI_API_KEY": FAKE_PROVIDER_KEY, "AI_RESPONSE_MODE": "auto", "AI_ENABLE_THINKING": "auto",
        "AI_MAX_TOKENS": "2048", "AI_TIMEOUT_SECONDS": "20",
    }.items():
        monkeypatch.setenv(setting, default)
    monkeypatch.setenv(name, value)
    reply = request("POST", "/api/v1/advice", json={"report_id": "a" * 32})
    assert reply.status_code == 503 and reply.json()["error"]["code"] == code
    assert FAKE_PROVIDER_KEY not in reply.text


def test_upstream_failure_leaves_scan_score_and_rule_advice_intact(monkeypatch, local_repository):
    monkeypatch.setattr(api, "snapshots", AdviceSnapshots())
    monkeypatch.setattr(AISettings, "from_environment", lambda: MODEL)

    async def mock_advice(settings, snapshot):
        return await generate_advice(settings, snapshot, httpx.MockTransport(
            lambda _: httpx.Response(401, text=FAKE_PROVIDER_KEY),
        ))

    monkeypatch.setattr(api, "generate_advice", mock_advice)
    scan_request = {"url": "https://github.com/example/project"}
    first = request("POST", "/api/v1/scans", json=scan_request).json()
    failure = request("POST", "/api/v1/advice", json={"report_id": first["report_id"]})
    second = request("POST", "/api/v1/scans", json=scan_request).json()
    assert failure.status_code == 502 and failure.json()["error"]["code"] == "ai_auth_failed"
    assert FAKE_PROVIDER_KEY not in failure.text
    assert second["score"] == first["score"]
    assert second["risk_summary"]["recommendations"] == first["risk_summary"]["recommendations"]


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


@pytest.mark.parametrize(("status", "code"), [(302, "ai_upstream_error"), (429, "ai_rate_limited"),
                                              (500, "ai_upstream_error")])
def test_provider_errors_never_return_upstream_body(status, code):
    with pytest.raises(AdviceError) as error:
        call(lambda request: httpx.Response(status, text=FAKE_PROVIDER_KEY,
                                           headers={"location": "https://example.invalid"}))
    assert error.value.code == code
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
