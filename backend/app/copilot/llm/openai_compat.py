from ...config import get_settings
from .base import LLMProvider, LLMRequest
from .http import HttpProvider


class OpenAICompatibleProvider(HttpProvider, LLMProvider):
    """Chat Completions API: OpenAI, or any compatible server (Ollama http://localhost:11434/v1, vLLM, LM Studio, gateways)."""
    name = "openai_compatible"

    def _build(self, req: LLMRequest):
        headers = {"content-type": "application/json"}
        if self.api_key:
            headers["authorization"] = f"Bearer {self.api_key}"
        param = get_settings().llm_openai_token_param
        body = {"model": self.model, "temperature": req.temperature, param: req.max_tokens,
                "messages": [{"role": "system", "content": req.system}, *req.messages]}
        return f"{self.base_url}/chat/completions", headers, body

    def _parse(self, data: dict):
        choices = data.get("choices")
        msg = choices[0].get("message") if isinstance(choices, list) and choices and isinstance(choices[0], dict) else None
        content = msg.get("content") if isinstance(msg, dict) else None
        u = data.get("usage") or {}
        return content if isinstance(content, str) else "", {"model": data.get("model"), "stop_reason": (choices[0] or {}).get("finish_reason") if choices else None,
                                                             "input_tokens": u.get("prompt_tokens"), "output_tokens": u.get("completion_tokens")}
