"""Provider adapters tested at the HTTP wire level with httpx.MockTransport (MOCKED network: no real provider is contacted)."""
import logging

import httpx
import pytest

from app.config import get_settings
from app.copilot import llm
from app.copilot.llm import LLMError, LLMRequest
from app.copilot.llm.base import redact

REQ = LLMRequest(system="SYS", messages=[{"role": "user", "content": "hello"}], max_tokens=50, temperature=0.1)
KEY = "sk-test-SECRETKEY1234567890"


@pytest.fixture
def cfg(monkeypatch):
    s = get_settings()
    def setter(**kw):
        for k, v in kw.items():
            monkeypatch.setattr(s, k, v)
    setter(llm_provider="anthropic", llm_model="m-1", llm_api_key=KEY, llm_base_url="", llm_max_retries=1, llm_timeout_seconds=5)
    return setter


def provider(handler):
    return llm.get_provider(transport=httpx.MockTransport(handler), sleep=lambda s: None)


def test_anthropic_request_shape_and_response_parsing(cfg):
    seen = {}
    def h(r):
        seen.update(url=str(r.url), headers=dict(r.headers), body=__import__("json").loads(r.content))
        return httpx.Response(200, json={"model": "m-1", "content": [{"type": "text", "text": "Hi "}, {"type": "text", "text": "there"}], "stop_reason": "end_turn", "usage": {"input_tokens": 7, "output_tokens": 3}}, headers={"request-id": "req_1"})
    res = provider(h).generate(REQ)
    assert res.text == "Hi there" and res.input_tokens == 7 and res.output_tokens == 3 and res.provider == "anthropic" and res.request_id == "req_1"
    assert seen["url"] == "https://api.anthropic.com/v1/messages" and seen["headers"]["x-api-key"] == KEY and seen["headers"]["anthropic-version"]
    assert seen["body"]["system"] == "SYS" and seen["body"]["max_tokens"] == 50 and seen["body"]["messages"] == REQ.messages and seen["body"]["model"] == "m-1"


def test_openai_compatible_request_shape_local_server_without_key(cfg):
    cfg(llm_provider="openai_compatible", llm_api_key="", llm_base_url="http://localhost:11434/v1")
    seen = {}
    def h(r):
        seen.update(url=str(r.url), headers=dict(r.headers), body=__import__("json").loads(r.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": " ok "}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 4, "completion_tokens": 2}})
    res = provider(h).generate(REQ)
    assert res.text == "ok" and res.provider == "openai_compatible" and res.output_tokens == 2
    assert seen["url"] == "http://localhost:11434/v1/chat/completions" and "authorization" not in seen["headers"]
    assert seen["body"]["messages"][0] == {"role": "system", "content": "SYS"} and seen["body"]["max_tokens"] == 50


def test_openai_token_param_configurable(cfg):
    cfg(llm_provider="openai_compatible", llm_openai_token_param="max_completion_tokens")
    seen = {}
    provider(lambda r: (seen.update(body=__import__("json").loads(r.content)), httpx.Response(200, json={"choices": [{"message": {"content": "x"}}]}))[1]).generate(REQ)
    assert seen["body"]["max_completion_tokens"] == 50 and "max_tokens" not in seen["body"]


@pytest.mark.parametrize("payload", [{"content": []}, {"content": [{"type": "text", "text": "   "}]}, {"content": "str"}, {}, {"content": [{"type": "tool_use"}]}])
def test_empty_or_malformed_anthropic_responses(cfg, payload):
    with pytest.raises(LLMError) as e:
        provider(lambda r: httpx.Response(200, json=payload)).generate(REQ)
    assert e.value.code == "llm_bad_response"


@pytest.mark.parametrize("payload", [{"choices": []}, {"choices": [{"message": {"content": None}}]}, {"choices": [{}]}, {"choices": "x"}])
def test_empty_or_malformed_openai_responses(cfg, payload):
    cfg(llm_provider="openai_compatible")
    with pytest.raises(LLMError) as e:
        provider(lambda r: httpx.Response(200, json=payload)).generate(REQ)
    assert e.value.code == "llm_bad_response"


def test_non_json_body(cfg):
    with pytest.raises(LLMError) as e:
        provider(lambda r: httpx.Response(200, content=b"<html>oops</html>")).generate(REQ)
    assert e.value.code == "llm_bad_response"


@pytest.mark.parametrize("status,code", [(401, "llm_auth_failed"), (403, "llm_auth_failed"), (404, "llm_model_not_found"), (400, "llm_bad_response")])
def test_non_retryable_statuses_are_not_retried(cfg, status, code):
    calls = []
    def h(r): calls.append(1); return httpx.Response(status, json={"error": {"message": f"bad key {KEY}"}})
    with pytest.raises(LLMError) as e:
        provider(h).generate(REQ)
    assert e.value.code == code and len(calls) == 1 and KEY not in str(e.value) and KEY not in e.value.message


def test_rate_limit_short_retry_after_is_retried_once_then_succeeds(cfg):
    calls = []
    def h(r):
        calls.append(1)
        return httpx.Response(429, headers={"retry-after": "1"}) if len(calls) == 1 else httpx.Response(200, json={"content": [{"type": "text", "text": "ok"}]})
    res = provider(h).generate(REQ)
    assert res.text == "ok" and res.attempts == 2


def test_rate_limit_long_retry_after_is_surfaced_not_slept(cfg):
    with pytest.raises(LLMError) as e:
        provider(lambda r: httpx.Response(429, headers={"retry-after": "120"})).generate(REQ)
    assert e.value.code == "llm_rate_limited" and e.value.status_code == 429 and e.value.retry_after == 120


def test_server_errors_retry_is_bounded(cfg):
    calls = []
    def h(r): calls.append(1); return httpx.Response(503)
    with pytest.raises(LLMError) as e:
        provider(h).generate(REQ)
    assert e.value.code == "llm_unavailable" and len(calls) == 2      # 1 try + max_retries(1)
    cfg(llm_max_retries=0); calls.clear()
    with pytest.raises(LLMError):
        provider(h).generate(REQ)
    assert len(calls) == 1
    cfg(llm_max_retries=99); calls.clear()                             # configuration can never cause unbounded retries
    with pytest.raises(LLMError):
        provider(h).generate(REQ)
    assert len(calls) == 4


def test_timeout_and_connection_errors(cfg):
    def timeout(r): raise httpx.ReadTimeout("slow", request=r)
    with pytest.raises(LLMError) as e:
        provider(timeout).generate(REQ)
    assert e.value.code == "llm_timeout" and e.value.status_code == 504
    def down(r): raise httpx.ConnectError("refused", request=r)
    with pytest.raises(LLMError) as e:
        provider(down).generate(REQ)
    assert e.value.code == "llm_unavailable"


def test_recovers_after_transient_failure(cfg):
    calls = []
    def h(r):
        calls.append(1)
        return httpx.Response(500) if len(calls) == 1 else httpx.Response(200, json={"content": [{"type": "text", "text": "back"}]})
    assert provider(h).generate(REQ).text == "back"


@pytest.mark.parametrize("kw,fragment", [
    ({"llm_model": ""}, "LLM_MODEL"), ({"llm_api_key": ""}, "LLM_API_KEY"), ({"llm_provider": "nope"}, "LLM_PROVIDER"),
    ({"llm_provider": "openai_compatible", "llm_api_key": "", "llm_base_url": ""}, "LLM_BASE_URL"),
])
def test_missing_or_invalid_configuration(cfg, kw, fragment):
    cfg(**kw)
    with pytest.raises(LLMError) as e:
        llm.get_provider()
    assert e.value.code == "llm_not_configured" and fragment in e.value.reason
    st = llm.status()
    assert st["configured"] is False and st["code"] == "llm_not_configured"


def test_status_never_contains_secrets(cfg):
    st = llm.status()
    assert st["configured"] is True and st["provider"] == "anthropic" and st["model"] == "m-1"
    assert KEY not in repr(st)


def test_redaction_and_logging_never_leak_keys(cfg, caplog):
    assert KEY not in redact(f"failed with key {KEY} and Bearer abcdefghijklmnop")
    assert "abcdefghijklmnop" not in redact("Authorization: Bearer abcdefghijklmnop")
    caplog.set_level(logging.WARNING, logger="agriintel.llm")
    with pytest.raises(LLMError):
        provider(lambda r: httpx.Response(401, json={"error": f"invalid {KEY}"})).generate(REQ)
    assert KEY not in caplog.text
