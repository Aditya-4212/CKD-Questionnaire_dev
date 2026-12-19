"""Version 22: JWT logins, and the database schema managed by Alembic (SQLite and PostgreSQL)."""
import os
import tempfile
from datetime import datetime, timedelta, timezone

os.environ.setdefault("CKD_DATA_DIR", tempfile.mkdtemp())

import jwt  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.autogenerate import compare_metadata  # noqa: E402
from alembic.migration import MigrationContext  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, inspect, text  # noqa: E402

from app import config, database  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Session, User  # noqa: E402


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module")
def c():
    config.LOGIN_REQUIRED_OVERRIDE = True
    with TestClient(app) as client:
        if ok(client.get("/api/auth/status"))["needs_setup"]:
            ok(client.post("/api/auth/setup", json={"username": "admin", "password": "admin-pass-1"}))
        yield client
    config.LOGIN_REQUIRED_OVERRIDE = None


def login(c, username, password):
    return ok(c.post("/api/auth/login", json={"username": username, "password": password}))["token"]


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


# ---------- JWT ----------
def test_login_returns_signed_jwt_with_role_and_expiry(c):
    token = login(c, "admin", "admin-pass-1")
    assert token.count(".") == 2
    claims = jwt.decode(token, config.JWT_SECRET, algorithms=["HS256"], issuer=config.JWT_ISSUER)
    assert claims["username"] == "admin" and claims["role"] == "admin"
    lifetime = claims["exp"] - claims["iat"]
    assert lifetime == config.SESSION_HOURS * 3600
    assert ok(c.get("/api/auth/me", headers=bearer(token)))["username"] == "admin"
    ok(c.get("/api/admin/dashboard", headers=bearer(token)))


def test_forged_tampered_expired_and_old_tokens_are_refused(c):
    token = login(c, "admin", "admin-pass-1")
    claims = jwt.decode(token, config.JWT_SECRET, algorithms=["HS256"], issuer=config.JWT_ISSUER)
    # signed with another key
    forged = jwt.encode(claims, "not-the-secret-" + "x" * 40, algorithm="HS256")
    assert c.get("/api/admin/dashboard", headers=bearer(forged)).status_code == 401
    # payload changed without re-signing
    head, _, sig = token.split(".")
    other = jwt.encode({**claims, "role": "admin", "sub": "999"}, "y" * 48, algorithm="HS256").split(".")[1]
    assert c.get("/api/admin/dashboard", headers=bearer(f"{head}.{other}.{sig}")).status_code == 401
    # "none" algorithm
    unsigned = jwt.encode(claims, None, algorithm="none") if hasattr(jwt, "encode") else ""
    assert c.get("/api/admin/dashboard", headers=bearer(unsigned)).status_code == 401
    # expired (correctly signed)
    past = datetime.now(timezone.utc) - timedelta(hours=1)
    expired = jwt.encode({**claims, "iat": past - timedelta(hours=1), "exp": past}, config.JWT_SECRET, algorithm="HS256")
    assert c.get("/api/admin/dashboard", headers=bearer(expired)).status_code == 401
    # a version 21 style opaque token
    assert c.get("/api/admin/dashboard", headers=bearer("abc123opaque")).status_code == 401
    # a valid signature for a session that was never issued
    stray = jwt.encode({**claims, "jti": "never-issued"}, config.JWT_SECRET, algorithm="HS256")
    assert c.get("/api/admin/dashboard", headers=bearer(stray)).status_code == 401


def test_logout_ends_the_login_immediately(c):
    token = login(c, "admin", "admin-pass-1")
    ok(c.get("/api/admin/dashboard", headers=bearer(token)))
    ok(c.post("/api/auth/logout", headers=bearer(token)))
    assert c.get("/api/admin/dashboard", headers=bearer(token)).status_code == 401


def test_deactivating_or_resetting_a_field_worker_signs_them_out(c):
    A = bearer(login(c, "admin", "admin-pass-1"))
    ok(c.post("/api/admin/field-workers", headers=A, json={"username": "jwt-worker", "password": "field-pass-1"}))
    worker = next(w for w in ok(c.get("/api/admin/field-workers", headers=A)) if w["username"] == "jwt-worker")
    t1 = login(c, "jwt-worker", "field-pass-1")
    ok(c.get("/api/field/assignments", headers=bearer(t1)))
    claims = jwt.decode(t1, config.JWT_SECRET, algorithms=["HS256"], issuer=config.JWT_ISSUER)
    assert claims["role"] == "field"
    # field workers never reach admin pages, whatever the token says
    assert c.get("/api/admin/dashboard", headers=bearer(t1)).status_code == 403

    ok(c.patch(f"/api/admin/field-workers/{worker['id']}", headers=A, json={"password": "field-pass-2"}))
    assert c.get("/api/field/assignments", headers=bearer(t1)).status_code == 401
    assert c.post("/api/auth/login", json={"username": "jwt-worker", "password": "field-pass-1"}).status_code == 401
    t2 = login(c, "jwt-worker", "field-pass-2")
    ok(c.patch(f"/api/admin/field-workers/{worker['id']}", headers=A, json={"active": False}))
    assert c.get("/api/field/assignments", headers=bearer(t2)).status_code == 401
    with SessionLocal() as db:
        assert db.query(Session).filter(Session.user_id == worker["id"]).count() == 0


def test_role_comes_from_the_database_not_the_token(c):
    """A field worker's token re-signed claiming 'admin' would need the secret; and even a genuine token keeps the
    account's current role."""
    A = bearer(login(c, "admin", "admin-pass-1"))
    ok(c.post("/api/admin/field-workers", headers=A, json={"username": "role-check", "password": "field-pass-1"}))
    token = login(c, "role-check", "field-pass-1")
    assert c.get("/api/admin/dashboard", headers=bearer(token)).status_code == 403


# ---------- migrations ----------
@pytest.mark.filterwarnings("ignore:Did not recognize type 'geography'")
def test_database_is_at_the_latest_migration_and_matches_the_models(c):
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0002_location_odk"
        diff = compare_metadata(MigrationContext.configure(conn, opts={
            "include_object": lambda obj, name, *a: name not in {"geom", "ix_surveys_geom", "spatial_ref_sys"},
            "compare_type": True}), Base.metadata)
    assert diff == [], f"models and migrations differ: {diff}"


def test_postgis_column_on_postgresql():
    if config.IS_SQLITE:
        pytest.skip("PostGIS is a PostgreSQL feature; SQLite uses the built-in distance calculation")
    assert database.postgis_available()
    with engine.connect() as conn:
        kind = conn.execute(text("SELECT is_generated FROM information_schema.columns "
                                 "WHERE table_name = 'surveys' AND column_name = 'geom'")).scalar()
        assert kind == "ALWAYS"
        assert conn.execute(text("SELECT 1 FROM pg_indexes WHERE indexname = 'ix_surveys_geom'")).scalar() == 1


def test_a_version_21_database_is_upgraded_without_losing_data():
    """Make a database exactly as version 21 left it (its schema, no Alembic table), with data, and open it."""
    folder = tempfile.mkdtemp()
    old = create_engine(f"sqlite:///{folder}/v21.db")
    with old.begin() as conn:
        command.upgrade(database.alembic_config(conn), database.BASELINE)
        conn.exec_driver_sql("DROP TABLE alembic_version")
        conn.exec_driver_sql("INSERT INTO users (username, full_name, password_hash, role, active, created_at) "
                             "VALUES ('old-worker', 'Old', 'x$y', 'field', 1, '2026-01-01 00:00:00')")
    database.migrate(old)
    with old.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0002_location_odk"
        assert conn.execute(text("SELECT username FROM users")).scalar() == "old-worker"
        columns = {col["name"] for col in inspect(conn).get_columns("surveys")}
        assert {"latitude", "longitude", "location_accuracy", "external_id"} <= columns
    database.migrate(old)  # opening it again changes nothing
    old.dispose()


def test_a_database_older_than_version_21_gets_its_missing_columns():
    """Before version 21 some columns and tables did not exist yet; they are added before Alembic takes over."""
    folder = tempfile.mkdtemp()
    old = create_engine(f"sqlite:///{folder}/v18.db")
    with old.begin() as conn:
        command.upgrade(database.alembic_config(conn), database.BASELINE)
        conn.exec_driver_sql("DROP TABLE alembic_version")
        conn.exec_driver_sql("DROP TABLE study_documents")
        conn.exec_driver_sql("DROP TABLE studies")
        conn.exec_driver_sql("ALTER TABLE questionnaires DROP COLUMN study_id")
        conn.exec_driver_sql("ALTER TABLE questions DROP COLUMN text_en")
    database.migrate(old)
    with old.connect() as conn:
        tables = set(inspect(conn).get_table_names())
        assert {"studies", "study_documents"} <= tables
        assert "study_id" in {col["name"] for col in inspect(conn).get_columns("questionnaires")}
        assert "text_en" in {col["name"] for col in inspect(conn).get_columns("questions")}
    old.dispose()


def test_migrations_can_be_reversed_and_reapplied():
    folder = tempfile.mkdtemp()
    scratch = create_engine(f"sqlite:///{folder}/roundtrip.db")
    database.migrate(scratch)
    with scratch.begin() as conn:
        command.downgrade(database.alembic_config(conn), database.BASELINE)
        assert "latitude" not in {col["name"] for col in inspect(conn).get_columns("surveys")}
        command.downgrade(database.alembic_config(conn), "base")
        assert set(inspect(conn).get_table_names()) <= {"alembic_version"}
    database.migrate(scratch)
    with scratch.connect() as conn:
        assert "external_id" in {col["name"] for col in inspect(conn).get_columns("consents")}
    scratch.dispose()


def test_database_url_spellings():
    """Every common PostgreSQL address spelling uses the psycopg 3 driver."""
    saved = os.environ.get("DATABASE_URL")
    try:
        for given in ("postgres://u:p@h:5432/d", "postgresql://u:p@h:5432/d", "postgresql+psycopg2://u:p@h:5432/d"):
            os.environ["DATABASE_URL"] = given
            assert config._database_url() == "postgresql+psycopg://u:p@h:5432/d"
        os.environ.pop("DATABASE_URL")
        assert config._database_url().startswith("sqlite:///")
    finally:
        if saved is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = saved


def test_a_weak_jwt_secret_is_refused(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "short")
    with pytest.raises(RuntimeError, match="at least 32"):
        config._jwt_secret()
    monkeypatch.setenv("JWT_SECRET", "k" * 40)
    assert config._jwt_secret() == "k" * 40


def test_login_is_on_by_default_and_only_ckd_login_enabled_switches_it(monkeypatch):
    monkeypatch.delenv("CKD_LOGIN_ENABLED", raising=False)
    assert config._login_enabled() is True  # version 23: login on unless switched off
    monkeypatch.setenv("LOGIN_REQUIRED", "0")  # the old name changes nothing
    assert config._login_enabled() is True
    for off in ("0", "false", "NO", "off"):
        monkeypatch.setenv("CKD_LOGIN_ENABLED", off)
        assert config._login_enabled() is False
    for on in ("1", "true", "yes", ""):
        monkeypatch.setenv("CKD_LOGIN_ENABLED", on)
        assert config._login_enabled() is True


# ---------- command line (server administration) ----------
def test_cli_creates_admin_and_resets_password(c, monkeypatch, capsys):
    from app import cli
    monkeypatch.setenv("CKD_NEW_PASSWORD", "cli-admin-pass-1")
    assert cli.main(["create-admin", "cli-admin", "--full-name", "CLI Admin"]) == 0
    token = login(c, "cli-admin", "cli-admin-pass-1")
    ok(c.get("/api/admin/dashboard", headers=bearer(token)))
    with pytest.raises(SystemExit, match="already exists"):
        cli.main(["create-admin", "cli-admin"])
    monkeypatch.setenv("CKD_NEW_PASSWORD", "cli-admin-pass-2")
    assert cli.main(["reset-password", "cli-admin"]) == 0
    assert c.get("/api/admin/dashboard", headers=bearer(token)).status_code == 401  # signed out everywhere
    login(c, "cli-admin", "cli-admin-pass-2")
    monkeypatch.setenv("CKD_NEW_PASSWORD", "short")
    with pytest.raises(SystemExit, match="at least 8"):
        cli.main(["reset-password", "cli-admin"])
    with pytest.raises(SystemExit, match="No account"):
        cli.main(["reset-password", "nobody-here"])
    assert cli.main(["list-users"]) == 0
    assert "cli-admin" in capsys.readouterr().out
    assert cli.main(["migrate"]) == 0
