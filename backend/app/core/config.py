"""Environment-backed settings for the local API process."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# config.py lives at backend/app/core/config.py, so parents[2] is backend/.
# Resolving from this file keeps .env loading independent of the process cwd.
_BACKEND_DIR = Path(__file__).resolve().parents[2]

# Qwen3 embedding models expect this instruct prefix on queries only.
# Document/passage embeddings must stay unprefixed or retrieval quality drops.
_DEFAULT_EMBEDDING_QUERY_PREFIX = (
    "Instruct: Given a question, retrieve relevant passages\nQuery: "
)


class Settings(BaseSettings):
    """Runtime configuration. LLM and embedding providers are independent."""

    model_config = SettingsConfigDict(
        env_file=str(_BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_base_url: str = "http://localhost:11434/v1"
    llm_api_key: str = "ollama"
    llm_model: str = "qwen3.5:9b"
    # Default "none" disables Qwen thinking tokens. An empty value omits the
    # parameter entirely because some OpenAI-compatible providers reject it.
    llm_reasoning_effort: str = "none"
    # 120s covers a cold local 9B load plus generation. 60s was enough after
    # the model was warm, but the first request after startup often exceeded it.
    llm_timeout_seconds: float = Field(default=120.0, gt=0)

    embedding_base_url: str = "http://localhost:11434/v1"
    embedding_api_key: str = "ollama"
    embedding_model: str = "qwen3-embedding:0.6b"
    embedding_query_prefix: str = _DEFAULT_EMBEDDING_QUERY_PREFIX
    embedding_timeout_seconds: float = Field(default=30.0, gt=0)

    db_path: str = "data/knowledge.db"
    chunk_size: int = Field(default=1000, gt=0)
    chunk_overlap: int = Field(default=150, ge=0)
    top_k: int = Field(default=5, gt=0)
    # 0.50 sits in the gap from the local eval score table: the lowest
    # answerable top score was 0.5768 and the highest unanswerable top score
    # was 0.4643. Raising it further risks false refusals on weaker but still
    # relevant matches. Lowering it lets weak, off-topic chunks into the prompt.
    min_score: float = Field(default=0.50, ge=0.0, le=1.0)

    @field_validator("embedding_query_prefix")
    @classmethod
    def unescape_query_prefix_newlines(cls, value: str) -> str:
        # .env files cannot store a raw newline reliably, so "\n" is accepted.
        return value.replace("\\n", "\n")

    @model_validator(mode="after")
    def chunk_overlap_must_be_smaller_than_size(self) -> "Settings":
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError(
                "CHUNK_OVERLAP must be smaller than CHUNK_SIZE so chunking can advance."
            )
        return self

    @property
    def llm_reasoning_effort_param(self) -> str | None:
        """Value to send with chat completions, or None to omit the field."""
        stripped = self.llm_reasoning_effort.strip()
        return stripped or None

    @property
    def resolved_db_path(self) -> Path:
        path = Path(self.db_path)
        if path.is_absolute():
            return path
        return _BACKEND_DIR / path


@lru_cache
def get_settings() -> Settings:
    return Settings()
