from __future__ import annotations

import hashlib
import hmac
import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from junin.config import get_settings
from junin.errors import AppError
from junin.models import AuthSession, Membership, Preferences, User, Workspace
from junin.security.crypto import new_token, token_hash
from junin.security.passwords import hash_password, needs_rehash, password_problems, verify_password
from junin.services.audit import audit
from junin.timeutil import utcnow

MAX_FAILED = 5
LOCK_MINUTES = 15


@dataclass(frozen=True)
class Ctx:
    """Authenticated request context. Workspace is always resolved server-side."""

    user_id: uuid.UUID | None
    workspace_id: uuid.UUID
    timezone: str
    actor: str
    session_id: uuid.UUID | None = None
    scope: str = "write"  # read|write for API tokens; sessions are write


def normalize_email(email: str) -> str:
    return email.strip().lower()


def csrf_for(session_id: uuid.UUID) -> str:
    secret = get_settings().csrf_secret.encode()
    return hmac.new(secret, f"csrf:{session_id}".encode(), hashlib.sha256).hexdigest()


def create_owner(db: Session, email: str, password: str, display_name: str, timezone: str) -> User:
    problems = password_problems(password)
    if problems:
        raise AppError(422, "weak_password", " ".join(problems))
    email_n = normalize_email(email)
    if db.scalar(select(User).where(User.email == email_n)):
        raise AppError(409, "user_exists", "Já existe um usuário com este e-mail.")
    user = User(email=email_n, password_hash=hash_password(password), display_name=display_name, timezone=timezone)
    ws = Workspace(name=f"Junin de {display_name}", timezone=timezone)
    db.add_all([user, ws])
    db.flush()
    db.add(Membership(workspace_id=ws.id, user_id=user.id, role="owner"))
    db.add(Preferences(workspace_id=ws.id, data={"timezone": timezone}))
    audit(db, ws.id, f"user:{user.id}", "owner.created", "user", user.id)
    return user


def login(db: Session, email: str, password: str) -> tuple[User, AuthSession, str]:
    email_n = normalize_email(email)
    user = db.scalar(select(User).where(User.email == email_n))
    now = utcnow()
    if user and user.locked_until and user.locked_until > now:
        verify_password(None, password)
        raise AppError(429, "account_locked", "Muitas tentativas. Aguarde alguns minutos e tente novamente.")
    if not verify_password(user.password_hash if user else None, password) or user is None:
        if user:
            user.failed_logins += 1
            if user.failed_logins >= MAX_FAILED:
                user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
                user.failed_logins = 0
            membership = db.scalar(select(Membership).where(Membership.user_id == user.id))
            audit(db, membership.workspace_id if membership else None, f"user:{user.id}", "auth.login", outcome="denied")
            db.commit()
        raise AppError(401, "invalid_credentials", "E-mail ou senha incorretos.")
    membership = db.scalar(select(Membership).where(Membership.user_id == user.id))
    if membership is None:
        raise AppError(403, "no_workspace", "Usuário sem workspace.")
    user.failed_logins = 0
    user.locked_until = None
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    token = new_token()
    sess = AuthSession(
        user_id=user.id,
        workspace_id=membership.workspace_id,
        token_hash=token_hash(token),
        expires_at=now + timedelta(hours=get_settings().session_ttl_hours),
        last_seen_at=now,
        reauth_at=now,
    )
    db.add(sess)
    audit(db, membership.workspace_id, f"user:{user.id}", "auth.login")
    db.commit()
    return user, sess, token


def resolve_session(db: Session, token: str) -> tuple[User, AuthSession] | None:
    sess = db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash(token)))
    now = utcnow()
    if sess is None or sess.revoked_at is not None or sess.expires_at <= now:
        return None
    user = db.get(User, sess.user_id)
    if user is None:
        return None
    if sess.last_seen_at is None or (now - sess.last_seen_at) > timedelta(minutes=5):
        sess.last_seen_at = now
        db.commit()
    return user, sess


def logout(db: Session, sess: AuthSession) -> None:
    sess.revoked_at = utcnow()
    audit(db, sess.workspace_id, f"user:{sess.user_id}", "auth.logout")
    db.commit()


def reauthenticate(db: Session, user: User, sess: AuthSession, password: str) -> None:
    if not verify_password(user.password_hash, password):
        audit(db, sess.workspace_id, f"user:{user.id}", "auth.reauth", outcome="denied")
        db.commit()
        raise AppError(401, "invalid_credentials", "Senha incorreta.")
    sess.reauth_at = utcnow()
    audit(db, sess.workspace_id, f"user:{user.id}", "auth.reauth")
    db.commit()


def require_recent_auth(sess: AuthSession | None) -> None:
    window = timedelta(minutes=get_settings().reauth_window_minutes)
    if sess is None or sess.reauth_at is None or utcnow() - sess.reauth_at > window:
        raise AppError(403, "reauth_required", "Confirme sua senha para continuar.")


def change_password(db: Session, user: User, sess: AuthSession, current: str, new: str) -> None:
    if not verify_password(user.password_hash, current):
        raise AppError(401, "invalid_credentials", "Senha atual incorreta.")
    problems = password_problems(new)
    if problems:
        raise AppError(422, "weak_password", " ".join(problems))
    user.password_hash = hash_password(new)
    now = utcnow()
    for other in db.scalars(select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))):
        if other.id != sess.id:
            other.revoked_at = now
    audit(db, sess.workspace_id, f"user:{user.id}", "auth.password_changed")
    db.commit()


def admin_reset_password(db: Session, email: str, new: str) -> None:
    """Local administrative recovery (CLI only). Revokes every session of the user."""
    user = db.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None:
        raise AppError(404, "not_found", "Usuário não encontrado.")
    problems = password_problems(new)
    if problems:
        raise AppError(422, "weak_password", " ".join(problems))
    user.password_hash = hash_password(new)
    user.failed_logins = 0
    user.locked_until = None
    now = utcnow()
    for s in db.scalars(select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))):
        s.revoked_at = now
    membership = db.scalar(select(Membership).where(Membership.user_id == user.id))
    audit(db, membership.workspace_id if membership else None, "admin:cli", "auth.password_reset", "user", user.id)
    db.commit()
