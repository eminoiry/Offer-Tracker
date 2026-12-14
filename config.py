"""Application settings loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    app_name: str = "Offer Tracker"
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = 8000

    # Persistencia
    db_path: Path = Path("data/offers.db")
    search_filters_path: Path = Path("data/search_filters.json")

    # Telegram
    telegram_bot_token: SecretStr = Field(default=SecretStr(""))
    telegram_deals_channel_id: str = ""
    telegram_admin_usernames: list[str] = Field(default_factory=list)
    # IDs numéricos dos admins: o Telegram só deixa o bot escrever por id, não por @usuario.
    telegram_admin_chat_ids: list[int] = Field(default_factory=list)

    # Shopee Open API
    shopee_app_id: str = ""
    shopee_app_secret: SecretStr = Field(default=SecretStr(""))

    # Mercado Livre (authenticated scraper + meli.la link generation)
    mercadolivre_session_path: Path = Path("data/ml_session.json")
    mercadolivre_affiliate_template: str = "{url}"
    mercadolivre_affiliate_tag: str = ""
    mercadolivre_affiliate_param: str = "matt_tool"

    # Playwright
    playwright_headless: bool = True
    scraper_timeout_ms: int = 30_000
    scraper_proxies: str = ""
    max_concurrent_ml_scrapes: int = 1

    # WebUI auth
    webui_users_path: Path = Path("data/webui_users.txt")
    webui_admin_usernames: list[str] = Field(default_factory=list)
    secret_key_path: Path = Path("data/.secret_key")

    # Site sync (Cloudflare Pages POST /api/offers — Task 8/9)
    site_sync_url: str = ""
    site_sync_token: SecretStr = Field(default=SecretStr(""))
    site_base_url: str = ""
    site_kv_timeout_seconds: float = 30.0

    # ML session push to homelab (scripts/push_ml_session.py — dev machine only)
    ml_server_host: str = ""
    ml_server_user: str = ""
    ml_server_data_path: str = ""
    ml_server_compose_dir: str = ""

    @property
    def proxy_list(self) -> list[str]:
        if not self.scraper_proxies:
            return []
        return [p.strip() for p in self.scraper_proxies.split(",") if p.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
