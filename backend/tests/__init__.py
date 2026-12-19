import os

os.environ["GEMINI_REQUESTS_PER_MINUTE"] = "0"  # no pacing delays in tests

# The tests use a fresh SQLite file by default. To run them on PostgreSQL (+ PostGIS) instead, set
# TEST_DATABASE_URL to an EMPTY test database, e.g.
#   TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/ckd_test python -m pytest
# Everything in that database is deleted first. Never point it at a database with real data.
_test_db = os.environ.get("TEST_DATABASE_URL", "").strip()
if _test_db:
    from sqlalchemy import create_engine

    os.environ["DATABASE_URL"] = _test_db
    _url = _test_db.replace("postgresql://", "postgresql+psycopg://", 1) if _test_db.startswith("postgresql://") else _test_db
    _engine = create_engine(_url)
    with _engine.begin() as _conn:
        _conn.exec_driver_sql("DROP SCHEMA public CASCADE")
        _conn.exec_driver_sql("CREATE SCHEMA public")
    _engine.dispose()
else:
    os.environ.pop("DATABASE_URL", None)  # a DATABASE_URL in the shell must never receive test data
