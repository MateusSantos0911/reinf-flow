from __future__ import annotations

import base64
import sys
from pathlib import Path
from urllib.parse import urlparse


def load_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    env_path = root / ".env.production"
    errors: list[str] = []
    warnings: list[str] = []
    if not env_path.is_file():
        print("ERRO: .env.production não existe")
        return 1
    env = load_env(env_path)

    required = (
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "REINF_DATABASE_URL",
        "REINF_DOMAIN",
        "REINF_APP_BASE_URL",
        "REINF_SECRETS_KEY",
    )
    for key in required:
        value = env.get(key, "")
        if not value or "troque" in value.casefold() or "exemplo" in value.casefold():
            errors.append(f"{key} não foi configurado")

    domain = env.get("REINF_DOMAIN", "")
    if domain.startswith("http") or "/" in domain or ":" in domain:
        errors.append("REINF_DOMAIN deve conter somente o domínio")
    base_url = env.get("REINF_APP_BASE_URL", "")
    parsed = urlparse(base_url)
    if parsed.scheme != "https" or parsed.hostname != domain:
        errors.append("REINF_APP_BASE_URL deve ser https:// seguido de REINF_DOMAIN")
    allowed_hosts = {
        item.strip() for item in env.get("REINF_ALLOWED_HOSTS", "").split(",") if item.strip()
    }
    if domain and domain not in allowed_hosts:
        errors.append("REINF_ALLOWED_HOSTS deve incluir REINF_DOMAIN")
    if env.get("REINF_AUTH_ENABLED", "").lower() != "true":
        errors.append("REINF_AUTH_ENABLED deve ser true")
    if env.get("REINF_COOKIE_SECURE", "").lower() != "true":
        errors.append("REINF_COOKIE_SECURE deve ser true")
    if not env.get("REINF_DATABASE_URL", "").startswith("postgresql+psycopg://"):
        errors.append("REINF_DATABASE_URL deve usar PostgreSQL com psycopg")
    try:
        if len(base64.urlsafe_b64decode(env.get("REINF_SECRETS_KEY", ""))) != 32:
            errors.append("REINF_SECRETS_KEY não possui 32 bytes")
    except ValueError:
        errors.append("REINF_SECRETS_KEY não é base64 válida")
    if not env.get("REINF_SMTP_HOST") or not env.get("REINF_SMTP_FROM"):
        warnings.append("SMTP não configurado: recuperação por e-mail ficará indisponível")

    for item in errors:
        print(f"ERRO: {item}")
    for item in warnings:
        print(f"AVISO: {item}")
    if errors:
        print(f"Pré-publicação bloqueada: {len(errors)} erro(s).")
        return 1
    print("Pré-publicação aprovada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
