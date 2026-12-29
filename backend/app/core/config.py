from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

type Role = Literal["viewer", "tester", "admin"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://smoke:smoke@localhost/smoke"
    redis_url: str = "redis://localhost:6379/0"
    job_backend: Literal["inline", "celery"] = "inline"
    data_dir: Path = Path("data")

    # Tests, projects and benches come from this Git repository
    assets_repository: str = ""
    assets_branch: str = "main"
    assets_token: str = ""

    aad_authority: str = "https://login.microsoftonline.com"
    aad_tenant_id: str = ""
    aad_client_id: str = ""
    aad_allowed_domains: list[str] = []
    # Sign in with any name and role. Only to try the tool on one PC.
    dev_login: bool = False
    admins: list[str] = []
    default_role: Role = "viewer"
    session_hours: int = 12
    cookie_secure: bool = True

    lost_after_minutes: int = 10
    keep_days: int = 180  # files and events of a run. Its result stays
    max_file_bytes: int = 2_000_000_000
    log_json: bool = False  # one JSON object for each line, for a system that collects logs

    def check(self) -> None:
        with_microsoft = bool(self.aad_tenant_id and self.aad_client_id)
        if self.dev_login == with_microsoft:
            raise RuntimeError(
                "Set AAD_TENANT_ID and AAD_CLIENT_ID for the sign-in with Microsoft, or only "
                "DEV_LOGIN=true to try the tool on one PC"
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
