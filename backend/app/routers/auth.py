from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DB

from .. import auth, config
from ..database import get_db
from ..models import Session, User

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Credentials(BaseModel):
    username: str
    password: str


class FirstAdmin(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    full_name: str = ""
    password: str = Field(min_length=8, max_length=128)


def user_out(u: User) -> dict:
    return {"id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role, "active": u.active}


def real_admins(db: DB):
    return db.query(User).filter(User.role == "admin", User.username != config.LOCAL_ADMIN)


@router.get("/status")
def status(db: DB = Depends(get_db)):
    return {"needs_setup": real_admins(db).count() == 0, "login_required": config.login_required(),
            "field_login_required": config.field_login_required(),
            # The address phones use (set by "python run.py --lan", or CKD_FIELD_URL on a server); shown on the
            # field worker's sign-in details instead of a 127.0.0.1 address that only works on this computer.
            "field_url": config.field_url()}


@router.post("/setup")
def setup(body: FirstAdmin, request: Request, db: DB = Depends(get_db)):
    """Creates the first administrator. Works once, and only from the computer running the server.

    A request that came through a proxy (it carries a forwarding header) is never treated as local: the header could
    be written by anyone, so "X-Forwarded-For: 127.0.0.1" must not be able to claim the administrator account."""
    forwarded = any(h in request.headers for h in ("x-forwarded-for", "forwarded", "x-real-ip"))
    if forwarded or (request.client and request.client.host not in ("127.0.0.1", "::1", "testclient")):
        raise HTTPException(403, "Create the first admin on the computer that runs the server "
                                 "(on a server: python -m app.cli create-admin <username>)")
    if body.username.strip().lower() == config.LOCAL_ADMIN:
        raise HTTPException(400, "That username is reserved")
    if real_admins(db).count():
        raise HTTPException(409, "An administrator already exists")
    db.add(User(username=body.username.strip().lower(), full_name=body.full_name,
                password_hash=auth.hash_password(body.password), role="admin"))
    db.commit()
    return {"ok": True}


@router.post("/login")
def login(body: Credentials, db: DB = Depends(get_db)):
    token, user = auth.login(db, body.username, body.password)
    return {"token": token, "user": user_out(user)}


@router.get("/me")
def me(user: User = Depends(auth.current_user)):
    return user_out(user)


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


@router.post("/password")
def change_password(body: PasswordChange, token: str = Depends(auth.bearer), db: DB = Depends(get_db)):
    """Change your own password. Your other signed-in devices are signed out; this one stays signed in."""
    user = auth.current_user(token, db)
    if user.username == config.LOCAL_ADMIN:
        raise HTTPException(400, "Login is switched off, so there is no password to change")
    if not auth.verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "The current password is not right")
    if body.new_password == body.current_password:
        raise HTTPException(400, "Choose a password different from the current one")
    user.password_hash = auth.hash_password(body.new_password)
    keep = auth.session_hash(token)
    db.query(Session).filter(Session.user_id == user.id, Session.token_hash != keep).delete()
    db.commit()
    return {"ok": True}


@router.post("/logout")
def logout(token: str = Depends(auth.bearer), db: DB = Depends(get_db)):
    auth.logout(db, token)
    return {"ok": True}
