"""Environment-backed settings.

The demonstration clock is intentionally fixed. Reconciliation windows are
defined against DEMO_AS_OF so a dataset generated in January–March 2026 still
produces the same timing results whenever the suite is run.
"""

from datetime import date
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg://regledger:regledger@localhost:5435/regledger"
    secret_key: str = "dev-only-not-for-production"
    demo_mode: bool = True
    demo_as_of: date = date(2026, 4, 15)
    reporting_timezone: str = "Europe/London"
    access_token_minutes: int = 720
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    seed_on_startup: bool = False
    payment_count: int = 10000
    upload_dir: str = str(REPO_ROOT / "data" / "uploads")
    export_dir: str = str(REPO_ROOT / "data" / "exports")

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


def get_settings() -> Settings:
    return Settings()
