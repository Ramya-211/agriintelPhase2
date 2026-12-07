from .base import LLMProvider, LLMRequest
from .http import HttpProvider


class AnthropicProvider(HttpProvider, LLMProvider):
    """Anthropic Messages API (https://api.anthropic.com/v1/messages) or a compatible gateway via LLM_BASE_URL."""
    name = "anthropic"
    VERSION = "2023-06-01"

    def _build(self, req: LLMRequest):
        headers = {"x-api-key": self.api_key, "anthropic-version": self.VERSION, "content-type": "application/json"}
        body = {"model": self.model, "max_tokens": req.max_tokens, "temperature": req.temperature, "system": req.system, "messages": req.messages}
        return f"{self.base_url}/v1/messages", headers, body

    def _parse(self, data: dict):
        blocks = data.get("content")
        text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text") if isinstance(blocks, list) else ""
        u = data.get("usage") or {}
        return text, {"model": data.get("model"), "stop_reason": data.get("stop_reason"), "input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens")}
