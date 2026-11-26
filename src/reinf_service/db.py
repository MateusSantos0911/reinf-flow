from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy import event as sa_event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker, with_loader_criteria

from .config import settings
from .tenancy import TenantScoped, current_company_id


class Base(DeclarativeBase):
    pass


connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, pool_pre_ping=True, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@sa_event.listens_for(Session, "do_orm_execute")
def _apply_company_scope(execute_state) -> None:
    company_id = current_company_id.get()
    if (
        company_id is not None
        and execute_state.is_select
        and not execute_state.execution_options.get("skip_company_scope")
    ):
        execute_state.statement = execute_state.statement.options(
            with_loader_criteria(
                TenantScoped,
                lambda model: model.company_id == company_id,
                include_aliases=True,
            )
        )


@sa_event.listens_for(Session, "before_flush")
def _assign_company_scope(session, _flush_context, _instances) -> None:
    company_id = current_company_id.get()
    if company_id is None:
        return
    for item in session.new:
        if isinstance(item, TenantScoped) and item.company_id is None:
            item.company_id = company_id


def get_session() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session
