"""The ONLY place the application talks to a language model. See client.py for the call used by the Copilot."""
from ...config import get_settings
from .anthropic import AnthropicProvider
from .base import ERRORS, LLMError, LLMProvider, LLMRequest, LLMResponse, redact  # noqa: F401
from .openai_compat import OpenAICompatibleProvider

PROVIDERS = {"anthropic": AnthropicProvider, "openai_compatible": OpenAICompatibleProvider}
_DEFAULT_BASE = {"anthropic": "https://api.anthropic.com", "openai_compatible": "https://api.openai.com/v1"}


def config_problem() -> str | None:
    """Why the provider can't be used (never includes secrets), or None when configuration is complete."""
    s = get_settings()
    if s.llm_provider not in PROVIDERS:
        return f"LLM_PROVIDER must be one of {sorted(PROVIDERS)}"
    if not s.llm_model.strip():
        return "LLM_MODEL is not set"
    if s.llm_provider == "anthropic" and not s.llm_api_key.strip():
        return "LLM_API_KEY is not set"
    if s.llm_provider == "openai_compatible" and not (s.llm_api_key.strip() or s.llm_base_url.strip()):
        return "LLM_API_KEY (hosted) or LLM_BASE_URL (local server) is not set"
    return None


def status() -> dict:
    s = get_settings()
    problem = config_problem()
    return {"configured": problem is None, "provider": s.llm_provider if s.llm_provider in PROVIDERS else None, "model": s.llm_model or None,
            "reason": problem, "code": None if problem is None else "llm_not_configured"}


def get_provider(transport=None, sleep=None) -> LLMProvider:
    """Build the configured provider, or raise LLMError('llm_not_configured'). Called per request, so config problems surface cleanly."""
    problem = config_problem()
    if problem:
        raise LLMError("llm_not_configured", problem)
    s = get_settings()
    kw = {"transport": transport} if transport else {}
    if sleep:
        kw["sleep"] = sleep
    return PROVIDERS[s.llm_provider](model=s.llm_model, api_key=s.llm_api_key, base_url=s.llm_base_url or _DEFAULT_BASE[s.llm_provider],
                                     timeout=s.llm_timeout_seconds, max_retries=max(0, min(s.llm_max_retries, 3)), **kw)
