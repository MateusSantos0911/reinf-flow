from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, ClassVar, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware

from .audit import record_audit
from .certificate_store import save_company_certificate
from .config import settings
from .db import SessionLocal, get_session
from .mailer import send_password_reset
from .models import (
    AuditLog,
    AuthThrottle,
    Batch,
    Company,
    CompanyCertificate,
    CompanyMembership,
    Event,
    Job,
    PasswordResetToken,
    R1000Preflight,
    Receipt,
    User,
    UserRole,
    UserSession,
)
from .security import (
    hash_password,
    normalize_email,
    password_needs_rehash,
    random_token,
    secure_equal,
    token_hash,
    utcnow,
    verify_password,
)
from .tenancy import current_company_id

SESSION_COOKIE = "reinf_session"
COMPANY_COOKIE = "reinf_company"
SessionDep = Annotated[Session, Depends(get_session)]
router = APIRouter(prefix="/api/v1")


class SetupRequest(BaseModel):
    company_name: str = Field(min_length=2, max_length=160)
    registration_number: str = Field(min_length=8, max_length=14)
    full_name: str = Field(min_length=2, max_length=160)
    email: str = Field(min_length=5, max_length=320)
    password: str = Field(min_length=12, max_length=1024)
    bootstrap_token: str | None = None


class LoginRequest(BaseModel):
    email: str
    password: str


class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20)
    password: str = Field(min_length=12, max_length=1024)


class CompanyCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    registration_number: str = Field(min_length=8, max_length=14)


class UserCreateRequest(BaseModel):
    email: str
    full_name: str = Field(min_length=2, max_length=160)
    initial_password: str = Field(min_length=12, max_length=1024)
    role: Literal["admin", "operator", "viewer"] = "viewer"


class MembershipUpdateRequest(BaseModel):
    role: Literal["admin", "operator", "viewer"]
    active: bool = True


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _is_local(request: Request) -> bool:
    host = request.client.host if request.client else ""
    return host in {"127.0.0.1", "::1", "testclient"}


def _cookie(response: Response, name: str, value: str, *, max_age: int) -> None:
    response.set_cookie(
        name,
        value,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def _issue_session(session: Session, user: User, response: Response) -> UserSession:
    raw_token = random_token()
    expires = utcnow() + timedelta(hours=settings.session_hours)
    row = UserSession(
        user_id=user.id,
        token_hash=token_hash(raw_token),
        csrf_token=random_token(24),
        expires_at=expires,
    )
    session.add(row)
    user.last_login_at = utcnow()
    session.flush()
    _cookie(response, SESSION_COOKIE, raw_token, max_age=settings.session_hours * 3600)
    return row


def _throttle_key(kind: str, request: Request, identity: str) -> str:
    address = request.client.host if request.client else "unknown"
    return token_hash(f"{kind}|{address}|{normalize_email(identity)}")


def _consume_attempt(
    session: Session,
    *,
    key_hash: str,
    limit: int,
    window: timedelta,
    block_for: timedelta,
) -> tuple[bool, AuthThrottle]:
    now = utcnow()
    row = session.get(AuthThrottle, key_hash)
    if row is None:
        row = AuthThrottle(key_hash=key_hash, attempts=0, window_started_at=now)
        session.add(row)
    if row.blocked_until and _aware(row.blocked_until) > now:
        return False, row
    if now - _aware(row.window_started_at) >= window:
        row.attempts = 0
        row.window_started_at = now
        row.blocked_until = None
    row.attempts += 1
    row.updated_at = now
    if row.attempts > limit:
        row.blocked_until = now + block_for
        return False, row
    return True, row


def _request_context(request: Request) -> tuple[User, Company, CompanyMembership, UserSession]:
    if not settings.auth_enabled:
        raise HTTPException(status_code=404, detail="authentication is not enabled")
    user = getattr(request.state, "user", None)
    company = getattr(request.state, "company", None)
    membership = getattr(request.state, "membership", None)
    user_session = getattr(request.state, "user_session", None)
    if not all((user, company, membership, user_session)):
        raise HTTPException(status_code=401, detail="authentication required")
    return user, company, membership, user_session


def _require_admin(request: Request) -> tuple[User, Company, CompanyMembership, UserSession]:
    context = _request_context(request)
    if context[2].role != UserRole.ADMIN.value:
        raise HTTPException(status_code=403, detail="company administrator permission required")
    return context


class AuthTenantMiddleware(BaseHTTPMiddleware):
    PUBLIC_PATHS: ClassVar[set[str]] = {
        "/login",
        "/health",
        "/api/v1/auth/status",
        "/api/v1/auth/setup",
        "/api/v1/auth/login",
        "/api/v1/auth/password/forgot",
        "/api/v1/auth/password/reset",
    }

    async def dispatch(self, request: Request, call_next):
        if (
            not settings.auth_enabled
            or request.url.path in self.PUBLIC_PATHS
            or request.url.path.startswith("/static/")
        ):
            return await call_next(request)

        raw_token = request.cookies.get(SESSION_COOKIE, "")
        with SessionLocal() as session:
            user_session = (
                session.scalar(
                    select(UserSession).where(
                        UserSession.token_hash == token_hash(raw_token),
                        UserSession.revoked_at.is_(None),
                    )
                )
                if raw_token
                else None
            )
            if user_session is None or _aware(user_session.expires_at) <= utcnow():
                if request.url.path == "/" and request.method == "GET":
                    return RedirectResponse("/login", status_code=303)
                return JSONResponse({"detail": "authentication required"}, status_code=401)
            user = session.get(User, user_session.user_id)
            if user is None or not user.active:
                return JSONResponse({"detail": "authentication required"}, status_code=401)
            memberships = list(
                session.execute(
                    select(CompanyMembership, Company)
                    .join(Company, Company.id == CompanyMembership.company_id)
                    .where(
                        CompanyMembership.user_id == user.id,
                        CompanyMembership.active.is_(True),
                        Company.active.is_(True),
                    )
                    .order_by(Company.name)
                )
            )
            requested = request.headers.get("X-Reinf-Company") or request.cookies.get(
                COMPANY_COOKIE
            )
            selected = next(
                (
                    (membership, company)
                    for membership, company in memberships
                    if str(company.id) == requested
                ),
                memberships[0] if memberships else None,
            )
            if selected is None:
                return JSONResponse({"detail": "user has no authorized company"}, status_code=403)
            membership, company = selected
            if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
                csrf = request.headers.get("X-CSRF-Token", "")
                if not csrf or not secure_equal(csrf, user_session.csrf_token):
                    return JSONResponse({"detail": "invalid CSRF token"}, status_code=403)
                viewer_allowed = (
                    request.url.path == "/api/v1/auth/logout"
                    or request.url.path.startswith("/api/v1/auth/company/")
                )
                if membership.role == UserRole.VIEWER.value and not viewer_allowed:
                    return JSONResponse({"detail": "read-only permission"}, status_code=403)
            request.state.user = user
            request.state.company = company
            request.state.membership = membership
            request.state.user_session = user_session
            user_session.last_seen_at = utcnow()
            session.commit()
            user_id = user.id
            company_id = company.id
            role = membership.role

        tenant_token = current_company_id.set(company_id)
        response = None
        try:
            response = await call_next(request)
            if request.cookies.get(COMPANY_COOKIE) != str(company_id):
                _cookie(
                    response, COMPANY_COOKIE, str(company_id), max_age=settings.session_hours * 3600
                )
            return response
        finally:
            if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
                with SessionLocal() as audit_session:
                    record_audit(
                        audit_session,
                        company_id=company_id,
                        user_id=user_id,
                        action=f"http.{request.method.lower()}",
                        entity_type="route",
                        entity_id=request.url.path,
                        result="success"
                        if response is not None and response.status_code < 400
                        else "error",
                        ip_address=request.client.host if request.client else None,
                        user_agent=request.headers.get("user-agent"),
                        details={
                            "status_code": response.status_code if response is not None else 500,
                            "role": role,
                        },
                    )
                    audit_session.commit()
            current_company_id.reset(tenant_token)


@router.get("/auth/status")
def auth_status(session: SessionDep) -> dict:
    return {
        "enabled": settings.auth_enabled,
        "setup_required": (session.scalar(select(func.count()).select_from(User)) or 0) == 0,
        "cookie_secure": settings.cookie_secure,
    }


@router.post("/auth/setup", status_code=201)
def setup(payload: SetupRequest, request: Request, response: Response, session: SessionDep) -> dict:
    if (session.scalar(select(func.count()).select_from(User)) or 0) != 0:
        raise HTTPException(status_code=409, detail="initial administrator already exists")
    if not _is_local(request) and (
        not settings.bootstrap_token
        or not payload.bootstrap_token
        or not secure_equal(payload.bootstrap_token, settings.bootstrap_token)
    ):
        raise HTTPException(status_code=403, detail="valid bootstrap token required")
    registration = "".join(
        character for character in payload.registration_number if character.isalnum()
    ).upper()
    company = Company(name=payload.company_name.strip(), registration_number=registration)
    user = User(
        email=normalize_email(payload.email),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
    )
    session.add_all([company, user])
    session.flush()
    session.add(
        CompanyMembership(user_id=user.id, company_id=company.id, role=UserRole.ADMIN.value)
    )
    for model in (Event, Batch, Receipt, Job, R1000Preflight):
        session.execute(
            update(model).where(model.company_id.is_(None)).values(company_id=company.id)
        )
    login_session = _issue_session(session, user, response)
    record_audit(
        session,
        company_id=company.id,
        user_id=user.id,
        action="auth.initial_setup",
        entity_type="company",
        entity_id=str(company.id),
        ip_address=request.client.host if request.client else None,
    )
    session.commit()
    _cookie(response, COMPANY_COOKIE, str(company.id), max_age=settings.session_hours * 3600)
    return {
        "user": {"id": user.id, "email": user.email, "full_name": user.full_name},
        "company": {"id": company.id, "name": company.name},
        "csrf_token": login_session.csrf_token,
    }


@router.post("/auth/login")
def login(payload: LoginRequest, request: Request, response: Response, session: SessionDep) -> dict:
    allowed, throttle = _consume_attempt(
        session,
        key_hash=_throttle_key("login", request, payload.email),
        limit=10,
        window=timedelta(minutes=15),
        block_for=timedelta(minutes=15),
    )
    if not allowed:
        session.commit()
        raise HTTPException(status_code=429, detail="too many login attempts; try again later")
    user = session.scalar(select(User).where(User.email == normalize_email(payload.email)))
    if user is None or not user.active or not verify_password(payload.password, user.password_hash):
        record_audit(
            session,
            action="auth.login",
            result="error",
            ip_address=request.client.host if request.client else None,
            details={"email_hash": token_hash(normalize_email(payload.email))},
        )
        session.commit()
        raise HTTPException(status_code=401, detail="e-mail or password is invalid")
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
    memberships = list(
        session.scalars(
            select(CompanyMembership).where(
                CompanyMembership.user_id == user.id, CompanyMembership.active.is_(True)
            )
        )
    )
    if not memberships:
        raise HTTPException(status_code=403, detail="user has no authorized company")
    # With autoflush disabled, a throttle created for this first attempt is
    # still pending and cannot be passed to Session.delete(). A successful
    # login must discard it without ever persisting it; existing throttle rows
    # are removed normally.
    if throttle in session.new:
        session.expunge(throttle)
    else:
        session.delete(throttle)
    login_session = _issue_session(session, user, response)
    company_id = memberships[0].company_id
    _cookie(response, COMPANY_COOKIE, str(company_id), max_age=settings.session_hours * 3600)
    record_audit(
        session,
        company_id=company_id,
        user_id=user.id,
        action="auth.login",
        ip_address=request.client.host if request.client else None,
    )
    session.commit()
    return {"csrf_token": login_session.csrf_token}


@router.get("/auth/me")
def me(request: Request, session: SessionDep) -> dict:
    user, company, membership, user_session = _request_context(request)
    companies = list(
        session.execute(
            select(Company, CompanyMembership.role)
            .join(CompanyMembership, CompanyMembership.company_id == Company.id)
            .where(
                CompanyMembership.user_id == user.id,
                CompanyMembership.active.is_(True),
                Company.active.is_(True),
            )
            .order_by(Company.name)
        )
    )
    certificate = session.get(CompanyCertificate, company.id)
    return {
        "user": {"id": user.id, "email": user.email, "full_name": user.full_name},
        "company": {
            "id": company.id,
            "name": company.name,
            "registration_number": company.registration_number,
            "role": membership.role,
        },
        "companies": [{"id": item.id, "name": item.name, "role": role} for item, role in companies],
        "csrf_token": user_session.csrf_token,
        "certificate": {
            "configured": certificate is not None,
            "subject": certificate.subject if certificate else None,
            "expires_at": certificate.expires_at if certificate else None,
        },
    }


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, session: SessionDep) -> None:
    user, company, _membership, user_session = _request_context(request)
    user_session.revoked_at = utcnow()
    record_audit(session, company_id=company.id, user_id=user.id, action="auth.logout")
    session.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(COMPANY_COOKIE, path="/")


@router.post("/auth/company/{company_id}")
def switch_company(
    company_id: uuid.UUID, request: Request, response: Response, session: SessionDep
) -> dict:
    user, _company, _membership, _user_session = _request_context(request)
    membership = session.scalar(
        select(CompanyMembership).where(
            CompanyMembership.user_id == user.id,
            CompanyMembership.company_id == company_id,
            CompanyMembership.active.is_(True),
        )
    )
    company = session.get(Company, company_id)
    if membership is None or company is None or not company.active:
        raise HTTPException(status_code=403, detail="company is not authorized")
    _cookie(response, COMPANY_COOKIE, str(company_id), max_age=settings.session_hours * 3600)
    return {"id": company.id, "name": company.name, "role": membership.role}


@router.post("/auth/password/forgot", status_code=202)
def forgot_password(payload: ForgotPasswordRequest, request: Request, session: SessionDep) -> dict:
    allowed, _throttle = _consume_attempt(
        session,
        key_hash=_throttle_key("password-reset", request, payload.email),
        limit=5,
        window=timedelta(hours=1),
        block_for=timedelta(hours=1),
    )
    if not allowed:
        session.commit()
        return {
            "message": "Se o e-mail estiver cadastrado, enviaremos as instruções de redefinição."
        }
    user = session.scalar(
        select(User).where(User.email == normalize_email(payload.email), User.active.is_(True))
    )
    debug_token = None
    if user is not None:
        raw = random_token()
        session.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=token_hash(raw),
                expires_at=utcnow() + timedelta(minutes=30),
            )
        )
        reset_url = f"{settings.app_base_url}/login?reset={raw}"
        try:
            delivered = send_password_reset(user.email, reset_url)
        except OSError:
            delivered = False
        if settings.password_reset_debug and _is_local(request):
            debug_token = raw
        record_audit(
            session,
            user_id=user.id,
            action="auth.password_reset_requested",
            result="success" if delivered else "pending_mail_configuration",
            ip_address=request.client.host if request.client else None,
        )
        session.commit()
    if user is None:
        session.commit()
    result = {"message": "Se o e-mail estiver cadastrado, enviaremos as instruções de redefinição."}
    if debug_token:
        result["debug_token"] = debug_token
    return result


@router.post("/auth/password/reset")
def reset_password(payload: ResetPasswordRequest, session: SessionDep) -> dict:
    row = session.scalar(
        select(PasswordResetToken).where(
            PasswordResetToken.token_hash == token_hash(payload.token),
            PasswordResetToken.used_at.is_(None),
        )
    )
    if row is None or _aware(row.expires_at) <= utcnow():
        raise HTTPException(status_code=422, detail="reset token is invalid or expired")
    user = session.get(User, row.user_id)
    if user is None or not user.active:
        raise HTTPException(status_code=422, detail="reset token is invalid or expired")
    user.password_hash = hash_password(payload.password)
    row.used_at = utcnow()
    session.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    record_audit(session, user_id=user.id, action="auth.password_reset_completed")
    session.commit()
    return {"message": "Senha redefinida. Entre novamente."}


@router.post("/admin/companies", status_code=201)
def create_company(
    payload: CompanyCreateRequest, request: Request, response: Response, session: SessionDep
) -> dict:
    actor, current_company, _membership, _user_session = _require_admin(request)
    registration = "".join(
        character for character in payload.registration_number if character.isalnum()
    ).upper()
    if session.scalar(select(Company.id).where(Company.registration_number == registration)):
        raise HTTPException(status_code=409, detail="company registration is already registered")
    company = Company(name=payload.name.strip(), registration_number=registration)
    session.add(company)
    session.flush()
    session.add(
        CompanyMembership(user_id=actor.id, company_id=company.id, role=UserRole.ADMIN.value)
    )
    record_audit(
        session,
        company_id=current_company.id,
        user_id=actor.id,
        action="company.created",
        entity_type="company",
        entity_id=str(company.id),
    )
    session.commit()
    _cookie(response, COMPANY_COOKIE, str(company.id), max_age=settings.session_hours * 3600)
    return {
        "id": company.id,
        "name": company.name,
        "registration_number": company.registration_number,
        "role": UserRole.ADMIN.value,
    }


@router.get("/admin/users")
def list_users(request: Request, session: SessionDep) -> list[dict]:
    _user, company, _membership, _user_session = _require_admin(request)
    rows = session.execute(
        select(User, CompanyMembership)
        .join(CompanyMembership, CompanyMembership.user_id == User.id)
        .where(CompanyMembership.company_id == company.id)
        .order_by(User.full_name)
    )
    return [
        {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "active": user.active and membership.active,
            "role": membership.role,
            "last_login_at": user.last_login_at,
        }
        for user, membership in rows
    ]


@router.post("/admin/users", status_code=201)
def create_user(payload: UserCreateRequest, request: Request, session: SessionDep) -> dict:
    actor, company, _membership, _user_session = _require_admin(request)
    email = normalize_email(payload.email)
    user = session.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(
            email=email,
            full_name=payload.full_name.strip(),
            password_hash=hash_password(payload.initial_password),
        )
        session.add(user)
        session.flush()
    existing = session.get(CompanyMembership, (user.id, company.id))
    if existing:
        raise HTTPException(status_code=409, detail="user already belongs to this company")
    membership = CompanyMembership(user_id=user.id, company_id=company.id, role=payload.role)
    session.add(membership)
    record_audit(
        session,
        company_id=company.id,
        user_id=actor.id,
        action="user.created",
        entity_type="user",
        entity_id=str(user.id),
        details={"role": payload.role},
    )
    session.commit()
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": membership.role,
    }


@router.patch("/admin/users/{user_id}")
def update_membership(
    user_id: uuid.UUID, payload: MembershipUpdateRequest, request: Request, session: SessionDep
) -> dict:
    actor, company, _membership, _user_session = _require_admin(request)
    membership = session.get(CompanyMembership, (user_id, company.id))
    if membership is None:
        raise HTTPException(status_code=404, detail="company user not found")
    if user_id == actor.id and (not payload.active or payload.role != UserRole.ADMIN.value):
        raise HTTPException(
            status_code=409, detail="you cannot remove your own administrator access"
        )
    membership.role = payload.role
    membership.active = payload.active
    record_audit(
        session,
        company_id=company.id,
        user_id=actor.id,
        action="user.permission_updated",
        entity_type="user",
        entity_id=str(user_id),
        details={"role": payload.role, "active": payload.active},
    )
    session.commit()
    return {"id": user_id, "role": membership.role, "active": membership.active}


@router.post("/admin/certificate")
async def upload_certificate(
    request: Request,
    session: SessionDep,
    file: Annotated[UploadFile, File()],
    password: Annotated[str, Form()],
) -> dict:
    actor, company, _membership, _user_session = _require_admin(request)
    data = await file.read()
    if not data or len(data) > 1024 * 1024:
        raise HTTPException(status_code=422, detail="PFX must be between 1 byte and 1 MB")
    try:
        row = save_company_certificate(
            session, company_id=company.id, pfx_data=data, password=password, updated_by=actor.id
        )
    except (RuntimeError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    record_audit(
        session,
        company_id=company.id,
        user_id=actor.id,
        action="certificate.updated",
        entity_type="company",
        entity_id=str(company.id),
        details={
            "fingerprint_sha256": row.fingerprint_sha256,
            "expires_at": row.expires_at.isoformat(),
        },
    )
    session.commit()
    return {
        "configured": True,
        "subject": row.subject,
        "expires_at": row.expires_at,
        "fingerprint_sha256": row.fingerprint_sha256,
    }


@router.get("/admin/audit")
def list_audit(request: Request, session: SessionDep, limit: int = 100) -> list[dict]:
    _require_admin(request)
    rows = session.scalars(
        select(AuditLog).order_by(AuditLog.created_at.desc()).limit(max(1, min(limit, 500)))
    )
    return [
        {
            "id": row.id,
            "user_id": row.user_id,
            "action": row.action,
            "entity_type": row.entity_type,
            "entity_id": row.entity_id,
            "result": row.result,
            "ip_address": row.ip_address,
            "details": row.details,
            "created_at": row.created_at,
        }
        for row in rows
    ]
