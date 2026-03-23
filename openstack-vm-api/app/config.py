"""
Application configuration using pydantic-settings.
All values can be overridden via environment variables or .env file.
"""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Application ──────────────────────────────────────────────────────────
    app_name: str = "OpenStack VM Lifecycle API"
    app_version: str = "1.0.0"
    environment: Literal["development", "staging", "production"] = "development"
    debug: bool = False
    use_mock: bool = False
    log_level: str = "INFO"

    # ── Server ───────────────────────────────────────────────────────────────
    host: str = "0.0.0.0"
    port: int = 8000
    workers: int = 1

    # ── API Security ─────────────────────────────────────────────────────────
    api_key_header: str = "X-API-Key"
    # Comma-separated list of valid API keys (in production, use a secrets manager)
    api_keys: str = "dev-key-change-me-in-production"
    jwt_secret: str = "super-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    # ── OpenStack ─────────────────────────────────────────────────────────────
    os_auth_url: str = "http://localhost:5000/v3"
    os_username: str = "admin"
    os_password: str = "secret"
    os_project_name: str = "admin"
    os_user_domain_name: str = "Default"
    os_project_domain_name: str = "Default"
    os_region_name: str = "RegionOne"
    os_interface: str = "public"
    os_identity_api_version: int = 3
    os_connect_timeout: int = 10
    os_request_timeout: int = 30

    # ── Retry / Resilience ───────────────────────────────────────────────────
    retry_attempts: int = 3
    retry_wait_seconds: float = 1.0
    retry_max_wait_seconds: float = 10.0

    # ── Rate Limiting ─────────────────────────────────────────────────────────
    rate_limit_enabled: bool = True
    rate_limit_requests: int = 100
    rate_limit_window_seconds: int = 60

    @property
    def api_keys_list(self) -> list[str]:
        return [k.strip() for k in self.api_keys.split(",") if k.strip()]

    @property
    def openstack_conn_params(self) -> dict:
        return {
            "auth_url": self.os_auth_url,
            "username": self.os_username,
            "password": self.os_password,
            "project_name": self.os_project_name,
            "user_domain_name": self.os_user_domain_name,
            "project_domain_name": self.os_project_domain_name,
            "region_name": self.os_region_name,
            "interface": self.os_interface,
            "identity_api_version": self.os_identity_api_version,
        }

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    """Cached settings singleton — import this everywhere."""
    return Settings()
