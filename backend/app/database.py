"""Database connection and schema migrations.

SQLite (a file in the data folder) is used on a single computer; PostgreSQL + PostGIS on a server
(DATABASE_URL in backend/.env or the environment). The schema is created and upgraded by Alembic
(backend/migrations) every time the app starts, so a database from any earlier version is brought up to date.
"""
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from . import config

config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

if config.IS_SQLITE:
    engine = create_engine(config.DB_URL, connect_args={"check_same_thread": False, "timeout": 30})

    @event.listens_for(engine, "connect")
    def _pragmas(conn, _):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()
else:
    # pool_pre_ping: a connection dropped by the server (restart, idle timeout) is replaced, not reported as an error.
    engine = create_engine(config.DB_URL, pool_pre_ping=True, pool_size=10, max_overflow=20)


SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
BASELINE = "0001_baseline"  # the schema of version 21, the last version without Alembic

# Columns added after the first release, before Alembic was used: (table, column, SQL definition).
# Applied only to old SQLite databases that are older than the version 21 schema, then the database is marked as
# being at BASELINE and Alembic takes over.
ADDED_COLUMNS = [
    ("surveys", "collection_mode", "VARCHAR(16) NOT NULL DEFAULT 'field_worker'"),
    ("surveys", "public_link_id", "INTEGER REFERENCES public_form_links(id)"),
    ("variables", "evidence_ids", "JSON NOT NULL DEFAULT '[]'"),
    ("documents", "issuer", "VARCHAR(300) NOT NULL DEFAULT ''"),
    ("documents", "publication_year", "VARCHAR(40) NOT NULL DEFAULT ''"),
    ("documents", "edition", "VARCHAR(120) NOT NULL DEFAULT ''"),
    ("documents", "jurisdiction", "VARCHAR(120) NOT NULL DEFAULT ''"),
    ("documents", "canonical_status", "VARCHAR(12) NOT NULL DEFAULT 'current'"),
    ("documents", "superseded_by", "INTEGER REFERENCES documents(id)"),
    ("pages", "printed_label", "VARCHAR(20)"),  # NULL = not yet detected; filled in at startup
    ("evidence", "printed_page", "VARCHAR(20) NOT NULL DEFAULT ''"),
    ("evidence", "page_confirmed", "BOOLEAN NOT NULL DEFAULT 0"),
    ("questions", "options", "JSON NOT NULL DEFAULT '[]'"),
    ("questionnaire_versions", "reviewed", "BOOLEAN NOT NULL DEFAULT 1"),
    ("questions", "language", "VARCHAR(8) NOT NULL DEFAULT 'en'"),
    ("questions", "text_en", "TEXT NOT NULL DEFAULT ''"),
    ("questionnaires", "language", "VARCHAR(8) NOT NULL DEFAULT 'en'"),
    ("questionnaire_versions", "language", "VARCHAR(8) NOT NULL DEFAULT 'en'"),
    ("questionnaires", "study_id", "INTEGER"),
]

# Tables that version 21 created without Alembic. A database with these but no alembic_version table is
# from version 21 or earlier.
LEGACY_TABLES = {"users", "documents", "questions", "surveys"}


def _legacy_sqlite_columns(conn) -> None:
    """Bring a SQLite database made by a version before 21 up to the version 21 schema (additive only)."""
    from .models import Base as _ModelsBase  # noqa: F401  (models must be imported so every table is known)
    # Tables added in later releases than the database: create them as version 21 had them.
    Base.metadata.create_all(conn, tables=[t for name, t in Base.metadata.tables.items()
                                           if name not in inspect(conn).get_table_names()
                                           and name in BASELINE_TABLES])
    for table, column, definition in ADDED_COLUMNS:
        existing = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})").fetchall()}
        if column not in existing:
            conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


BASELINE_TABLES = {
    "users", "sessions", "documents", "pages", "domains", "evidence", "variables", "questions", "questionnaires",
    "questionnaire_versions", "assignments", "public_form_links", "respondents", "consents", "surveys", "responses",
    "observations", "pipeline_runs", "generated_questions", "studies", "study_documents",
}


def alembic_config(connection=None):
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", config.DB_URL.replace("%", "%%"))
    if connection is not None:
        cfg.attributes["connection"] = connection
    return cfg


def migrate(target=None) -> None:
    """Create or upgrade the schema to the latest version (called at startup; target: another engine, for tests)."""
    from alembic import command

    from . import models  # noqa: F401  (registers every table)

    target = target or engine
    with target.begin() as conn:
        tables = set(inspect(conn).get_table_names())
        if "alembic_version" not in tables and LEGACY_TABLES <= tables:
            # Made by version 21 or earlier: same tables, no migration history yet.
            if conn.dialect.name == "sqlite":
                _legacy_sqlite_columns(conn)
            command.stamp(alembic_config(conn), BASELINE)
    with target.begin() as conn:
        command.upgrade(alembic_config(conn), "head")


def postgis_available() -> bool:
    """True on PostgreSQL when the PostGIS extension is installed in this database."""
    if config.IS_SQLITE:
        return False
    with engine.connect() as conn:
        return bool(conn.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'postgis'")).scalar())


def ensure_schema():
    """Kept for code written against version 21: the schema is now managed by migrate()."""
    migrate()
