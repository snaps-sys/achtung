from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # relative sqlite and upload paths follow cwd, which breaks outside repo root.
    model_config = SettingsConfigDict(env_prefix="ACHTUNG_", extra="ignore")

    database_url: str = "sqlite:///./achtung.db"
    upload_dir: Path = Path("./uploads")
    coordinator_addr: str = "127.0.0.1:50051"
    offline: bool = False
    cors_origins: list[str] = ["*"]
    # opt-in bearer tokens: set both in prod; unset leaves local dev open.
    callback_token: str | None = None
    admin_token: str | None = None
