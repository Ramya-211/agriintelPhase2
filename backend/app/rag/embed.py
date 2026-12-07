"""Optional dense embeddings through an OpenAI-compatible /embeddings endpoint (server-side credentials). Failures are raised, never hidden."""
import numpy as np
import httpx

from ..config import get_settings
from ..copilot.llm.base import redact


class EmbeddingError(RuntimeError):
    pass


def configured() -> bool:
    s = get_settings()
    return s.embedding_provider == "openai_compatible" and bool(s.embedding_model.strip()) and bool((s.embedding_base_url or s.embedding_api_key).strip())


def model_name() -> str | None:
    return get_settings().embedding_model if configured() else None


def embed(texts: list[str], transport=None) -> list[np.ndarray]:
    if not configured():
        raise EmbeddingError("Embedding provider is not configured (EMBEDDING_PROVIDER / EMBEDDING_MODEL / EMBEDDING_BASE_URL)")
    s = get_settings()
    base = (s.embedding_base_url or "https://api.openai.com/v1").rstrip("/")
    headers = {"content-type": "application/json", **({"authorization": f"Bearer {s.embedding_api_key}"} if s.embedding_api_key else {})}
    out: list[np.ndarray] = []
    try:
        with httpx.Client(timeout=s.embedding_timeout_seconds, transport=transport, trust_env=True) as c:
            for i in range(0, len(texts), 32):
                r = c.post(f"{base}/embeddings", headers=headers, json={"model": s.embedding_model, "input": texts[i:i + 32]})
                if r.status_code >= 400:
                    raise EmbeddingError(f"Embedding provider returned HTTP {r.status_code}")
                data = r.json().get("data")
                if not isinstance(data, list) or len(data) != len(texts[i:i + 32]):
                    raise EmbeddingError("Embedding provider returned an unexpected payload")
                out += [np.asarray(d["embedding"], dtype=np.float32) for d in sorted(data, key=lambda d: d.get("index", 0))]
    except httpx.HTTPError as e:
        raise EmbeddingError(redact(f"Embedding provider unreachable ({type(e).__name__})"))
    except (KeyError, ValueError, TypeError):
        raise EmbeddingError("Embedding provider returned an unusable payload")
    return out


def to_blob(v: np.ndarray) -> bytes:
    return np.asarray(v, dtype=np.float32).tobytes()


def from_blob(b: bytes) -> np.ndarray:
    return np.frombuffer(b, dtype=np.float32)
