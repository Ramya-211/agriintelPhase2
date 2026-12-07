"""Shared HTTP plumbing: bounded retry for transient failures and status → LLMError mapping."""
import logging
import time

import httpx

from ...config import get_settings
from .base import LLMError, LLMRequest, LLMResponse, redact

log = logging.getLogger("agriintel.llm")
MAX_RETRY_AFTER_S = 3.0


def map_status(status: int, headers) -> LLMError:
    if status in (401, 403):
        return LLMError("llm_auth_failed", f"HTTP {status}")
    if status == 404:
        return LLMError("llm_model_not_found", "HTTP 404")
    if status == 429:
        try:
            ra = float(headers.get("retry-after", ""))
        except ValueError:
            ra = None
        return LLMError("llm_rate_limited", "HTTP 429", retry_after=ra)
    if status in (408, 504):
        return LLMError("llm_timeout", f"HTTP {status}")
    if status >= 500:
        return LLMError("llm_unavailable", f"HTTP {status}")
    return LLMError("llm_bad_response", f"HTTP {status}")  # other 4xx: our request was rejected


class HttpProvider:
    name = "http"

    def __init__(self, model: str, api_key: str, base_url: str, timeout: float, max_retries: int, transport=None, sleep=time.sleep):
        self.model, self.api_key, self.base_url, self.timeout, self.max_retries = model, api_key, base_url.rstrip("/"), timeout, max_retries
        self._transport, self._sleep = transport, sleep

    # subclasses implement
    def _build(self, req: LLMRequest) -> tuple[str, dict, dict]: raise NotImplementedError
    def _parse(self, data: dict) -> tuple[str, dict]: raise NotImplementedError

    def _once(self, req: LLMRequest) -> LLMResponse:
        url, headers, body = self._build(req)
        t0 = time.monotonic()
        try:
            with httpx.Client(timeout=self.timeout, transport=self._transport, trust_env=True) as c:
                r = c.post(url, headers=headers, json=body)
        except httpx.TimeoutException:
            raise LLMError("llm_timeout", "client timeout")
        except httpx.HTTPError as e:
            raise LLMError("llm_unavailable", type(e).__name__)
        if r.status_code >= 400:
            raise map_status(r.status_code, r.headers)
        try:
            data = r.json()
        except ValueError:
            raise LLMError("llm_bad_response", "non-JSON body")
        try:
            text, meta = self._parse(data)
        except (AttributeError, TypeError, KeyError, IndexError, ValueError):
            raise LLMError("llm_bad_response", "unexpected payload shape")
        text = (text or "").strip()
        if not text:
            raise LLMError("llm_bad_response", "empty completion")
        return LLMResponse(text=text, provider=self.name, model=meta.get("model") or self.model, input_tokens=meta.get("input_tokens"),
                           output_tokens=meta.get("output_tokens"), latency_ms=int((time.monotonic() - t0) * 1000), stop_reason=meta.get("stop_reason"),
                           request_id=r.headers.get("request-id") or r.headers.get("x-request-id"))

    def generate(self, req: LLMRequest) -> LLMResponse:
        attempt = 0
        while True:
            attempt += 1
            try:
                res = self._once(req)
                res.attempts = attempt
                return res
            except LLMError as e:
                wait = e.retry_after if e.retry_after is not None else 0.5 * (2 ** (attempt - 1))
                if not e.transient or attempt > self.max_retries or wait > MAX_RETRY_AFTER_S:
                    log.warning("llm call failed provider=%s code=%s attempts=%d reason=%s", self.name, e.code, attempt, redact(e.reason))
                    raise
                self._sleep(wait)
