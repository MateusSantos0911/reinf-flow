from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    database_url: str
    environment: str
    pfx_path: Path | None
    pfx_password: str | None
    schema_dir: Path
    schema_catalog_path: Path
    rule_overlay_path: Path
    process_version: str
    worker_poll_seconds: float
    query_initial_delay_seconds: int
    query_max_delay_seconds: int
    r1000_preflight_max_age_hours: int
    auth_enabled: bool
    cookie_secure: bool
    session_hours: int
    bootstrap_token: str | None
    secrets_key: str | None
    password_reset_debug: bool
    app_base_url: str
    smtp_host: str | None
    smtp_port: int
    smtp_username: str | None
    smtp_password: str | None
    smtp_from: str | None
    smtp_starttls: bool
    allowed_hosts: tuple[str, ...]

    @property
    def tp_amb(self) -> int:
        return 1 if self.environment == "production" else 2

    @property
    def base_url(self) -> str:
        if self.environment == "production":
            return "https://reinf.receita.economia.gov.br"
        return "https://pre-reinf.receita.economia.gov.br"


def load_settings() -> Settings:
    pfx = os.getenv("REINF_PFX_PATH")
    return Settings(
        database_url=os.getenv("REINF_DATABASE_URL", "sqlite:///./reinf.db"),
        environment=os.getenv("REINF_ENVIRONMENT", "restricted"),
        pfx_path=Path(pfx).expanduser().resolve() if pfx else None,
        pfx_password=os.getenv("REINF_PFX_PASSWORD"),
        schema_dir=Path(os.getenv("REINF_SCHEMA_DIR", "./schemas")).resolve(),
        schema_catalog_path=Path(
            os.getenv("REINF_SCHEMA_CATALOG", "./schemas/catalog.json")
        ).resolve(),
        rule_overlay_path=Path(
            os.getenv("REINF_RULE_OVERLAYS", "./rules/r4000-overlays.json")
        ).resolve(),
        process_version=os.getenv("REINF_PROCESS_VERSION", "reinf-service-0.1.0"),
        worker_poll_seconds=float(os.getenv("REINF_WORKER_POLL_SECONDS", "2")),
        query_initial_delay_seconds=int(os.getenv("REINF_QUERY_INITIAL_DELAY_SECONDS", "5")),
        query_max_delay_seconds=int(os.getenv("REINF_QUERY_MAX_DELAY_SECONDS", "300")),
        r1000_preflight_max_age_hours=int(os.getenv("REINF_R1000_PREFLIGHT_MAX_AGE_HOURS", "24")),
        auth_enabled=os.getenv("REINF_AUTH_ENABLED", "false").lower() in {"1", "true", "yes"},
        cookie_secure=os.getenv("REINF_COOKIE_SECURE", "false").lower() in {"1", "true", "yes"},
        session_hours=int(os.getenv("REINF_SESSION_HOURS", "12")),
        bootstrap_token=os.getenv("REINF_BOOTSTRAP_TOKEN"),
        secrets_key=os.getenv("REINF_SECRETS_KEY"),
        password_reset_debug=os.getenv("REINF_PASSWORD_RESET_DEBUG", "false").lower()
        in {"1", "true", "yes"},
        app_base_url=os.getenv("REINF_APP_BASE_URL", "http://localhost:8000").rstrip("/"),
        smtp_host=os.getenv("REINF_SMTP_HOST"),
        smtp_port=int(os.getenv("REINF_SMTP_PORT", "587")),
        smtp_username=os.getenv("REINF_SMTP_USERNAME"),
        smtp_password=os.getenv("REINF_SMTP_PASSWORD"),
        smtp_from=os.getenv("REINF_SMTP_FROM"),
        smtp_starttls=os.getenv("REINF_SMTP_STARTTLS", "true").lower() in {"1", "true", "yes"},
        allowed_hosts=tuple(
            item.strip()
            for item in os.getenv("REINF_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(
                ","
            )
            if item.strip()
        ),
    )


settings = load_settings()
