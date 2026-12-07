"""Provider-neutral LLM types. Every failure becomes an LLMError with a stable code; nothing is ever answered on the provider's behalf."""
import re
from dataclasses import dataclass, field

from ...config import get_settings

# code -> (http status, user-facing message). Messages never contain provider bodies, keys or URLs.
ERRORS = {
    "llm_not_configured": (503, "The AI assistant isn't configured on this server yet."),
    "llm_auth_failed": (503, "The AI provider rejected the server's credentials. The administrator needs to check the configuration."),
    "llm_model_not_found": (503, "The configured AI model isn't available from the provider. The administrator needs to check the configuration."),
    "llm_rate_limited": (429, "The AI provider is rate-limiting requests. Please wait a moment and try again."),
    "llm_timeout": (504, "The AI provider took too long to respond. Please try again."),
    "llm_unavailable": (503, "The AI provider is temporarily unavailable. Please try again shortly."),
    "llm_bad_response": (502, "The AI provider returned an unusable response. Please try again."),
}
TRANSIENT = {"llm_timeout", "llm_unavailable", "llm_rate_limited"}


class LLMError(Exception):
    def __init__(self, code: str, reason: str = "", retry_after: float | None = None):
        self.code, self.reason, self.retry_after = code, redact(reason), retry_after
        self.status_code, self.message = ERRORS[code]
        super().__init__(f"{code}: {self.reason}" if self.reason else code)

    @property
    def transient(self) -> bool:
        return self.code in TRANSIENT


@dataclass
class LLMRequest:
    system: str
    messages: list[dict]          # [{"role": "user"|"assistant", "content": str}], alternating, ending with "user"
    max_tokens: int
    temperature: float


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: int = 0
    stop_reason: str | None = None
    request_id: str | None = None
    attempts: int = 1
    raw_meta: dict = field(default_factory=dict)


_KEY_PATTERNS = [re.compile(p) for p in (r"sk-[A-Za-z0-9_\-]{8,}", r"(?i)bearer\s+[A-Za-z0-9._\-]{8,}", r"(?i)(api[_-]?key|x-api-key|authorization)\s*[:=]\s*\S+")]


def redact(text: str) -> str:
    """Remove the configured keys and anything key-shaped from text destined for logs or errors."""
    if not text:
        return ""
    s = get_settings()
    for secret in (s.llm_api_key, s.embedding_api_key):
        if secret and len(secret) >= 6:
            text = text.replace(secret, "[redacted]")
    for p in _KEY_PATTERNS:
        text = p.sub("[redacted]", text)
    return text[:300]


class LLMProvider:
    name = "base"
    model = ""

    def generate(self, req: LLMRequest) -> LLMResponse:  # pragma: no cover - interface
        raise NotImplementedError
