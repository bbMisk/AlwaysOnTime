"""Typed application configuration backed by environment variables."""

from __future__ import annotations

import secrets
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    """Typed runtime settings loaded from environment or `.env`."""

    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), str(BACKEND_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_version: str = "3.0.0"
    aot_env: str = Field(default="development", alias="AOT_ENV")
    aot_log_level: str = Field(default="INFO", alias="AOT_LOG_LEVEL")
    aot_port: int = Field(default=8000, alias="AOT_PORT")
    aot_secret_key: str = Field(default="", alias="AOT_SECRET_KEY")
    aot_cors_origins: str = Field(
        default="http://127.0.0.1:5173,http://localhost:5173",
        alias="AOT_CORS_ORIGINS",
    )
    aot_database_path: str = Field(default="", alias="AOT_DATABASE_PATH")
    aot_allow_remote: bool = Field(default=True, alias="AOT_ALLOW_REMOTE")
    aot_allow_live_seed: bool = Field(default=True, alias="AOT_ALLOW_LIVE_SEED")
    aot_allow_compare_iframe: bool = Field(default=False, alias="AOT_ALLOW_COMPARE_IFRAME")

    mta_api_key: str = Field(default="", alias="MTA_API_KEY")
    ors_api_key: str = Field(default="", alias="ORS_API_KEY")
    firebase_credentials_path: str = Field(default="", alias="FIREBASE_CREDENTIALS_PATH")

    @property
    def is_production(self) -> bool:
        return self.aot_env.lower() == "production"

    @property
    def resolved_secret_key(self) -> str:
        raw = self.aot_secret_key.strip()
        if raw and raw != "change-me-to-a-long-random-secret-in-production":
            return raw
        if self.is_production:
            return secrets.token_hex(32)
        return "alwaysontime-v3-local-dev-secret-key"

    @property
    def resolved_db_path(self) -> Path:
        if self.aot_database_path:
            return Path(self.aot_database_path)
        return BACKEND_ROOT / "instance" / "alwaysontime_v3.db"

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.aot_cors_origins.split(",") if origin.strip()]

    @property
    def frontend_dist_dir(self) -> Path:
        return REPO_ROOT / "frontend" / "dist"
