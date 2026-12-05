from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    llm_provider: Literal["gemini", "openai"] = "gemini"
    gemini_api_key: SecretStr | None = None
    llm_model: str = "gemini-2.5-flash"
    openai_api_key: SecretStr | None = None
    openai_llm_model: str = "gpt-4o-mini"
    llm_max_tokens: int = 2048
    llm_timeout_s: float = 60.0
    llm_retries: int = 3

    db_path: str = "data/parser.db"
    arxiv_user_agent: str = "arxiv-qa/0.1 (contact: abhishek@example.com)"

    max_history_turns: int = 10
    cors_origins: list[str] = ["http://localhost:3000"]  # env: JSON list
    ingest_rate_per_min: int = 5     # per IP
    chat_rate_per_min: int = 20      # per IP

    max_paper_tokens: int = 150_000

    @model_validator(mode="after")
    def validate_llm_credentials(self) -> Settings:
        api_key = self.openai_api_key if self.llm_provider == "openai" else self.gemini_api_key
        if api_key is None or not api_key.get_secret_value().strip():
            raise ValueError(f"{self.llm_provider.upper()}_API_KEY is required for the selected LLM provider")
        return self

    @property
    def provider_api_key(self) -> str:
        api_key = self.openai_api_key if self.llm_provider == "openai" else self.gemini_api_key
        if api_key is None:
            raise ValueError(f"{self.llm_provider.upper()}_API_KEY is required for the selected LLM provider")
        return api_key.get_secret_value()

    @property
    def provider_model(self) -> str:
        return self.openai_llm_model if self.llm_provider == "openai" else self.llm_model


@lru_cache
def get_settings() -> Settings:
    return Settings()