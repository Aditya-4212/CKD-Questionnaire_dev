"""Password hashing (scrypt) and JWT logins.

A login returns a JSON Web Token signed with config.JWT_SECRET (HS256). It carries the user id, username, role and
an expiry (config.SESSION_HOURS). Every token also has a unique id (jti); its SHA-256 is kept in the sessions table,
so signing out, or deactivating the account, ends that login immediately, before the token would expire.
The user's role is always read from the database, never trusted from the token alone.
"""
import hashlib
import hmac
import secrets
import time
from datetime import timedelta, timezone

import jwt
from fastapi import Depends, Header, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DB

from . import config
from .database import get_db
from .models import Session, User, now

_failures: dict[str, list[float]] = {}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt, digest = stored.split("$")
    check = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(check.hex(), digest)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def login(db: DB, username: str, password: str) -> tuple[str, User]:
    key = username.strip().lower()
    recent = [t for t in _failures.get(key, []) if time.time() - t < 300]
    if len(recent) >= 5:
        raise HTTPException(429, "Too many failed attempts. Wait 5 minutes.")
    user = db.query(User).filter(User.username == key).first()
    if not user or not user.active or not verify_password(password, user.password_hash):
        _failures[key] = recent + [time.time()]
        raise HTTPException(401, "Wrong username or password")
    _failures.pop(key, None)
    token = issue_token(db, user)
    return token, user


def issue_token(db: DB, user: User) -> str:
    """Sign a new login token for this user and record its session."""
    issued = now()
    expires = issued + timedelta(hours=config.SESSION_HOURS)
    jti = secrets.token_urlsafe(24)
    db.add(Session(token_hash=_hash_token(jti), user_id=user.id, expires_at=expires))
    # Old sessions of this user that have expired are no longer needed.
    db.query(Session).filter(Session.user_id == user.id, Session.expires_at < issued).delete()
    db.commit()
    claims = {"sub": str(user.id), "username": user.username, "role": user.role, "jti": jti,
              "iss": config.JWT_ISSUER, "iat": issued.replace(tzinfo=timezone.utc),
              "exp": expires.replace(tzinfo=timezone.utc)}
    return jwt.encode(claims, config.JWT_SECRET, algorithm=config.JWT_ALGORITHM)


def decode_token(token: str) -> dict | None:
    """The token's claims if its signature, issuer and expiry are valid, else None."""
    try:
        return jwt.decode(token, config.JWT_SECRET, algorithms=[config.JWT_ALGORITHM], issuer=config.JWT_ISSUER,
                          options={"require": ["exp", "iat", "sub", "jti"]})
    except jwt.PyJWTError:
        return None


def _session_for(db: DB, token: str) -> Session | None:
    claims = decode_token(token) if token else None
    if not claims:
        return None
    session = db.get(Session, _hash_token(claims["jti"]))
    if not session or session.expires_at < now() or str(session.user_id) != claims["sub"]:
        return None
    return session


def session_hash(token: str) -> str:
    """The sessions-table key of a token ("" if the token is not valid)."""
    claims = decode_token(token) if token else None
    return _hash_token(claims["jti"]) if claims else ""


def logout(db: DB, token: str) -> None:
    claims = decode_token(token) if token else None
    if claims:
        db.query(Session).filter(Session.token_hash == _hash_token(claims["jti"])).delete()
        db.commit()


def end_sessions(db: DB, user_id: int) -> None:
    """Sign a user out everywhere (used when an account is deactivated or its password is reset)."""
    db.query(Session).filter(Session.user_id == user_id).delete()


def bearer(authorization: str = Header(default="")) -> str:
    return authorization.removeprefix("Bearer ").strip()


def local_admin(db: DB) -> User:
    """The built-in administrator used while login is switched off. It has a random password, so it
    can never be logged in to once login is switched back on."""
    user = db.query(User).filter(User.username == config.LOCAL_ADMIN).first()
    if not user:
        user = User(username=config.LOCAL_ADMIN, full_name="Administrator (login off)",
                    password_hash=hash_password(secrets.token_urlsafe(24)), role="admin")
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            # Another request created it at the same moment (the first page load sends several at once).
            db.rollback()
            return db.query(User).filter(User.username == config.LOCAL_ADMIN).one()
        db.refresh(user)
    return user


def current_user(token: str = Depends(bearer), db: DB = Depends(get_db)) -> User:
    session = _session_for(db, token)
    if session and session.user.active:
        return session.user
    if not config.login_required():
        return local_admin(db)
    raise HTTPException(401, "Please log in")


def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Administrator access only")
    return user


def require_field(user: User = Depends(current_user), x_field_worker: str = Header(default=""),
                  db: DB = Depends(get_db)) -> User:
    if user.role == "field":
        return user
    if not config.field_login_required():
        # Login off: the browser says which field worker is using the Field portal.
        worker = db.get(User, int(x_field_worker)) if x_field_worker.isdigit() else None
        if not worker or worker.role != "field":
            raise HTTPException(400, "Choose a field worker first")
        if not worker.active:
            raise HTTPException(403, "This field worker account is deactivated")
        return worker
    raise HTTPException(403, "Field worker access only")
