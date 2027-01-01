"""Environment-backed application settings."""
from __future__ import annotations

from functools import lru_cache

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url

from app.core.database_url import normalize_database_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", populate_by_name=True
    )
    app_name: str = "RiskDesk AI"
    app_env: str = "development"
    debug: bool = False
    session_secret: SecretStr = SecretStr("change-this-development-secret")
    # Full DATABASE_URL takes precedence when set, e.g.
    # postgresql://riskdesk:secret@postgres:5432/riskdesk
    # mysql://riskdesk:secret@mysql:3306/riskdesk
    # sqlite:///./riskdesk.db
    database_url_override: str = Field(
        default="", validation_alias=AliasChoices("DATABASE_URL", "database_url_override")
    )
    db_host: str = "127.0.0.1"
    db_port: int = 3306
    db_name: str = "riskdesk"
    db_user: str = "riskdesk"
    db_password: SecretStr = SecretStr("")
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_recycle_seconds: int = 1800
    redis_url: str = "redis://127.0.0.1:6379/0"
    ai_provider: str = "local"
    google_api_key: SecretStr = SecretStr("")
    google_ai_model: str = "gemini-2.0-flash"
    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = "gpt-4o-mini"
    sambanova_api_key: SecretStr = SecretStr("")
    redis_enabled: bool = False
    default_spread_bps: float = 2.0
    default_fee_rate: float = 0.0005
    default_slippage_factor: float = 0.0001
    initial_cash_balance: float = 100000.0
    max_position_concentration_pct: float = 50.0

    @property
    def database_url(self) -> URL:
        if self.database_url_override.strip():
            return make_url(normalize_database_url(self.database_url_override))
        return URL.create(
            "mysql+aiomysql",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
