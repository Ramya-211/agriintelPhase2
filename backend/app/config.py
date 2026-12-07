"""Central configuration. Every secret comes from the environment; nothing is hard-coded."""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    db_host: str = "127.0.0.1"
    db_port: int = 3306
    db_name: str = "agriintel"
    db_user: str = "agriintel"
    db_password: str = ""

    jwt_secret: str = ""
    jwt_expire_minutes: int = 720
    cookie_secure: bool = False
    cors_origins: str = "http://localhost:5173"

    weather_provider: str = "open_meteo"
    openweather_api_key: str = ""
    weather_base_url: str = "https://api.open-meteo.com/v1/forecast"
    weather_timeout_s: float = 8.0
    weather_fresh_minutes: int = 30          # a snapshot younger than this is served without calling the provider
    weather_alert_max_age_minutes: int = 360  # alerts/health only use snapshots at most this old

    # ---- Copilot LLM (server-side only; the browser never sees any of these) ----
    llm_provider: str = "anthropic"          # anthropic | openai_compatible
    llm_model: str = ""
    llm_api_key: str = ""
    llm_base_url: str = ""                    # anthropic default https://api.anthropic.com ; openai_compatible default https://api.openai.com/v1
    llm_timeout_seconds: float = 45.0
    llm_max_output_tokens: int = 900
    llm_temperature: float = 0.2
    llm_max_retries: int = 1                  # transient failures only (timeout / 5xx / short 429)
    llm_openai_token_param: str = "max_tokens"  # some OpenAI models need max_completion_tokens

    # ---- Embeddings (optional; BM25 lexical retrieval works without them) ----
    embedding_provider: str = "none"          # none | openai_compatible
    embedding_model: str = ""
    embedding_api_key: str = ""
    embedding_base_url: str = ""
    embedding_timeout_seconds: float = 20.0

    # ---- RAG ----
    rag_backend: str = "bm25"                 # bm25 (lexical) | hybrid (BM25 + dense, needs an embedding provider)
    rag_chunk_chars: int = 1100
    rag_chunk_overlap_chars: int = 150
    rag_top_k: int = 5
    rag_min_coverage: float = 0.4             # idf-weighted share of the question's content terms a chunk must contain
    rag_min_cosine: float = 0.35              # dense similarity floor (hybrid only; model dependent)
    rag_max_chunks_per_document: int = 2

    # ---- Copilot limits ----
    copilot_max_message_chars: int = 2000
    copilot_history_messages: int = 10
    copilot_max_context_chars: int = 14000
    copilot_rate_per_minute: int = 6
    copilot_rate_per_hour: int = 60

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
