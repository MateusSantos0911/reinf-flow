from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from .config import settings


class SchemaReleaseUnavailable(RuntimeError):
    """Raised when no confirmed schema release is active for an environment."""


@dataclass(frozen=True)
class SchemaSelection:
    release_id: str
    layout_version: str
    namespace_version: str
    environment: str
    effective_from: datetime
    schema_key: str
    path: Path
    package_sha256: str


class SchemaCatalog:
    def __init__(self, catalog_path: Path):
        self.catalog_path = catalog_path
        self.root = catalog_path.parent
        self.data: dict[str, Any] = json.loads(catalog_path.read_text(encoding="utf-8"))

    @staticmethod
    def environment_name(environment: str | int) -> str:
        if environment in (1, "1", "production"):
            return "production"
        if environment in (2, "2", "restricted"):
            return "restricted"
        raise ValueError(f"unsupported EFD-Reinf environment: {environment}")

    @staticmethod
    def _as_aware(value: datetime | None) -> datetime:
        if value is None:
            return datetime.now(UTC)
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value

    def _candidates(self, environment: str | int) -> list[tuple[datetime, dict, dict]]:
        name = self.environment_name(environment)
        candidates = []
        for release in self.data.get("releases", []):
            deployment = release.get("deployments", {}).get(name)
            if deployment:
                effective = datetime.fromisoformat(deployment["effective_from"])
                candidates.append((effective, release, deployment))
        return sorted(candidates, key=lambda item: item[0], reverse=True)

    def environment_summary(self, environment: str | int, at: datetime | None = None) -> dict:
        name = self.environment_name(environment)
        candidates = self._candidates(name)
        if not candidates:
            return {"environment": name, "status": "unavailable", "release_id": None}
        effective, release, deployment = candidates[0]
        return {
            "environment": name,
            "status": deployment["status"],
            "release_id": release["id"],
            "layout_version": release["layout_version"],
            "effective_from": effective.isoformat(),
            "effective_now": self._as_aware(at) >= effective,
            "source_note": deployment.get("source_note"),
        }

    def select(
        self,
        schema_key: str,
        environment: str | int,
        at: datetime | None = None,
    ) -> SchemaSelection:
        name = self.environment_name(environment)
        instant = self._as_aware(at)
        for effective, release, deployment in self._candidates(name):
            if effective > instant or deployment.get("status") != "active":
                continue
            filename = release.get("schemas", {}).get(schema_key)
            if not filename:
                continue
            path = self.root / release["directory"] / filename
            if not path.is_file():
                raise FileNotFoundError(f"catalogued XSD does not exist: {path}")
            return SchemaSelection(
                release_id=release["id"],
                layout_version=release["layout_version"],
                namespace_version=release["namespace_version"],
                environment=name,
                effective_from=effective,
                schema_key=schema_key,
                path=path,
                package_sha256=release["package_sha256"],
            )
        summary = self.environment_summary(name, instant)
        raise SchemaReleaseUnavailable(
            "no confirmed active schema release for "
            f"{name}: status={summary.get('status')}, "
            f"effective_from={summary.get('effective_from')}"
        )

    def verify(self, environment: str | int) -> dict:
        summary = self.environment_summary(environment)
        release_id = summary.get("release_id")
        release = next(
            (item for item in self.data.get("releases", []) if item["id"] == release_id),
            None,
        )
        if release is None:
            return {**summary, "integrity": "unavailable"}
        package_path = self.root / release["package"]
        actual_hash = None
        if package_path.is_file():
            actual_hash = hashlib.sha256(package_path.read_bytes()).hexdigest().upper()
        expected_hash = release["package_sha256"].upper()
        files_ok = all(
            (self.root / release["directory"] / filename).is_file()
            for filename in release.get("schemas", {}).values()
        )
        return {
            **summary,
            "integrity": "ok" if actual_hash == expected_hash and files_ok else "failed",
            "package_sha256": actual_hash,
            "expected_package_sha256": expected_hash,
            "schema_files_present": files_ok,
        }


@lru_cache(maxsize=1)
def get_schema_catalog() -> SchemaCatalog:
    return SchemaCatalog(settings.schema_catalog_path)
