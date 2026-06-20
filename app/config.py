from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Конфигурация приложения из переменных окружения / .env."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # core
    webhook_base_url: str = ""
    database_url: str = "postgresql+asyncpg://salebot:salebot@db:5432/salebot"
    fernet_key: str = ""
    timezone: str = "Europe/Moscow"

    # admin
    admin_login: str = "admin"
    admin_password: str = "change-me"
    session_secret: str = "change-me-too"

    # bootstrap creds (фолбэк, основное — в БД)
    bot_token: str = ""
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-6"

    # LLM-провайдер ответов: "polza" | "anthropic"
    llm_provider: str = "polza"
    # polza.ai — OpenAI-совместимый шлюз
    polza_api_key: str = ""
    polza_base_url: str = "https://polza.ai/api/v1"
    polza_model: str = "anthropic/claude-sonnet-4.5"

    @property
    def telegram_webhook_path(self) -> str:
        return "/webhook/telegram"

    @property
    def prodamus_webhook_path(self) -> str:
        return "/webhook/prodamus"

    @property
    def telegram_webhook_url(self) -> str:
        return f"{self.webhook_base_url.rstrip('/')}{self.telegram_webhook_path}"

    @property
    def prodamus_webhook_url(self) -> str:
        return f"{self.webhook_base_url.rstrip('/')}{self.prodamus_webhook_path}"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
