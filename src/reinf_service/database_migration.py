from __future__ import annotations

import argparse
import os
from collections.abc import Iterable

from sqlalchemy import create_engine, func, select

from . import models  # noqa: F401 - registers every mapped table
from .db import Base


def _chunks(rows: list[dict], size: int = 500) -> Iterable[list[dict]]:
    for index in range(0, len(rows), size):
        yield rows[index : index + size]


def migrate_database(source_url: str, target_url: str) -> dict[str, int]:
    if not source_url.startswith("sqlite"):
        raise ValueError("the source database must be SQLite")
    if not target_url.startswith("postgresql"):
        raise ValueError("the target database must be PostgreSQL")

    source = create_engine(source_url)
    target = create_engine(target_url, pool_pre_ping=True)
    Base.metadata.create_all(target)
    copied: dict[str, int] = {}

    with source.connect() as source_connection, target.begin() as target_connection:
        occupied = {
            table.name: target_connection.scalar(
                select(func.count()).select_from(table)
            )
            for table in Base.metadata.sorted_tables
        }
        nonempty = {name: count for name, count in occupied.items() if count}
        if nonempty:
            raise RuntimeError(
                "target database is not empty; migration was aborted: "
                + ", ".join(f"{name}={count}" for name, count in nonempty.items())
            )

        for table in Base.metadata.sorted_tables:
            rows = [
                dict(row)
                for row in source_connection.execute(select(table)).mappings()
            ]
            for chunk in _chunks(rows):
                target_connection.execute(table.insert(), chunk)
            copied[table.name] = len(rows)

    source.dispose()
    target.dispose()
    return copied


def run() -> None:
    parser = argparse.ArgumentParser(
        description="Copy the complete local EFD-Reinf database to an empty PostgreSQL database."
    )
    parser.add_argument(
        "--source",
        default=os.getenv("REINF_SOURCE_DATABASE_URL", "sqlite:///./reinf.db"),
    )
    parser.add_argument(
        "--target",
        default=os.getenv("REINF_TARGET_DATABASE_URL"),
    )
    arguments = parser.parse_args()
    if not arguments.target:
        raise SystemExit("--target or REINF_TARGET_DATABASE_URL is required")
    copied = migrate_database(arguments.source, arguments.target)
    for table, count in copied.items():
        print(f"{table}: {count}")


if __name__ == "__main__":
    run()

