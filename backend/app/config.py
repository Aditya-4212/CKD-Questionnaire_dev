"""Settings. Everything secret is read from backend/.env and never sent to the browser."""
import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
ENV_FILE = BACKEND_DIR / ".env"

load_dotenv(ENV_FILE)

DATA_DIR = Path(os.getenv("CKD_DATA_DIR", PROJECT_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
FRONTEND_DIST = PROJECT_DIR / "frontend" / "dist"


def _database_url() -> str:
    """PostgreSQL (with PostGIS) on a server: DATABASE_URL=postgresql://user:password@host:5432/dbname.
    Without DATABASE_URL the app uses a SQLite file in the data folder: right for one computer."""
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        return f"sqlite:///{(DATA_DIR / 'app.db').as_posix()}"
    # Use the psycopg 3 driver for every spelling of a PostgreSQL address.
    for prefix in ("postgres://", "postgresql://", "postgresql+psycopg2://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


DB_URL = _database_url()
IS_SQLITE = DB_URL.startswith("sqlite")


def _jwt_secret() -> str:
    """Key that signs login tokens. Set JWT_SECRET in .env on a server; otherwise one is made once and kept in
    the data folder, so logins survive a restart. Anyone with this key could forge a login: keep it private."""
    secret = os.getenv("JWT_SECRET", "").strip()
    if secret:
        if len(secret) < 32:
            raise RuntimeError("JWT_SECRET must be at least 32 characters. Make one with:  "
                               "python -c \"import secrets; print(secrets.token_urlsafe(48))\"")
        return secret
    path = DATA_DIR / "jwt_secret.key"
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        import secrets as _secrets
        path.write_text(_secrets.token_urlsafe(48), encoding="utf-8")
        try:
            path.chmod(0o600)
        except OSError:
            pass
    return path.read_text(encoding="utf-8").strip()


JWT_SECRET = _jwt_secret()
JWT_ALGORITHM = "HS256"
JWT_ISSUER = "ckd-uacr-app"

# Largest PDF accepted, in MB (1024 = 1 GB). Change it with MAX_UPLOAD_MB=... in backend/.env (read at startup).
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "1024"))
# Saved Gemini answers, so the same document and request always give the same questions.
GEMINI_CACHE_DIR = DATA_DIR / "gemini_cache"
SESSION_HOURS = 12

# Researcher login is ON: the first run asks for an administrator account (on the computer running the server),
# then everyone signs in. To switch it off on a single computer only (for a demonstration), start the app with
# CKD_LOGIN_ENABLED=0. A leftover LOGIN_REQUIRED=... in backend/.env has no effect either way.
LOCAL_ADMIN = "local-admin"
def _login_enabled() -> bool:
    return os.getenv("CKD_LOGIN_ENABLED", "1").strip().lower() not in ("0", "false", "no", "off")


LOGIN_ENABLED = _login_enabled()
LOGIN_REQUIRED_OVERRIDE: bool | None = None  # set by the tests


def login_required() -> bool:
    if LOGIN_REQUIRED_OVERRIDE is not None:
        return LOGIN_REQUIRED_OVERRIDE
    return LOGIN_ENABLED

RESPONDENT_GROUPS = {
    "doctor": "Doctor / Nephrologist",
    "health_worker": "Healthcare worker",
    "ckd_patient": "CKD patient",
    "community_member": "Community member",
    "patient": "Patient",  # any study topic (the simple study flow)
}

# Field workers always sign in with their own username and password, even while the administrator screens
# are open on this computer (login off). Set to False only to go back to picking a name from a list.
FIELD_LOGIN_REQUIRED = True
FIELD_LOGIN_OVERRIDE: bool | None = None  # set by the tests


def field_login_required() -> bool:
    if FIELD_LOGIN_OVERRIDE is not None:
        return FIELD_LOGIN_OVERRIDE
    return FIELD_LOGIN_REQUIRED or login_required()
SETTINGS = ["rural", "urban", "tribal", "not_recorded"]

DEFAULT_DOMAINS = [
    "CKD awareness", "UACR awareness", "Screening availability", "Screening accessibility",
    "Testing affordability", "Early detection", "Healthcare workforce", "Referral practices",
    "Follow-up and monitoring", "Government healthcare support",
]

DEFAULT_CONSENT = (
    "You are invited to take part in a research study on kidney disease screening. "
    "Taking part is voluntary. You may skip the survey or stop at any time without any effect "
    "on your care or employment. Your name, phone number and address will not be recorded. "
    "Do you agree to take part?"
)


def field_url() -> str:
    """The Field portal address to give field workers, if known (CKD_FIELD_URL, e.g. https://survey.example.org)."""
    url = os.getenv("CKD_FIELD_URL", "").strip().rstrip("/")
    return f"{url}/#field" if url else ""


def odk_settings() -> dict:
    """ODK Central server used by "Pull from ODK Central" (optional; CSV import works without it).
    Re-read each time, like the Gemini key, so adding it does not need a restart."""
    load_dotenv(ENV_FILE, override=True)
    return {
        "url": os.getenv("ODK_CENTRAL_URL", "").strip().rstrip("/"),
        "email": os.getenv("ODK_CENTRAL_EMAIL", "").strip(),
        "password": os.getenv("ODK_CENTRAL_PASSWORD", ""),
        "project_id": os.getenv("ODK_CENTRAL_PROJECT_ID", "").strip(),
    }


def gemini_settings() -> dict:
    """Re-read .env each time so adding a key does not need a restart."""
    load_dotenv(ENV_FILE, override=True)
    return {
        "api_key": os.getenv("GEMINI_API_KEY", "").strip(),
        "model": os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip(),
        "max_pages": int(os.getenv("MAX_PAGES_PER_ANALYSIS", "40")),
        "base_url": os.getenv("GEMINI_BASE_URL", "").strip(),  # used only by the tests
    }
