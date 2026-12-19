"""Version 24: fixes from the full review of version 23."""
import os
import tempfile

os.environ.setdefault("CKD_DATA_DIR", tempfile.mkdtemp())

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def c():
    config.LOGIN_REQUIRED_OVERRIDE = True
    with TestClient(app) as client:
        yield client
    config.LOGIN_REQUIRED_OVERRIDE = None


@pytest.mark.parametrize("header", ["X-Forwarded-For", "Forwarded", "X-Real-IP"])
def test_first_admin_cannot_be_claimed_with_a_forged_forwarding_header(c, header):
    """Behind a proxy (or with a forged header) a request is never 'the computer running the server'."""
    value = "for=127.0.0.1" if header == "Forwarded" else "127.0.0.1"
    r = c.post("/api/auth/setup", headers={header: value}, json={"username": "intruder", "password": "intruder-pass"})
    assert r.status_code == 403 and "create-admin" in r.json()["detail"]


def test_field_url_is_offered_only_when_known(c, monkeypatch):
    monkeypatch.delenv("CKD_FIELD_URL", raising=False)
    assert c.get("/api/auth/status").json()["field_url"] == ""
    monkeypatch.setenv("CKD_FIELD_URL", "http://192.168.1.20:8000/")
    assert c.get("/api/auth/status").json()["field_url"] == "http://192.168.1.20:8000/#field"


def test_docker_image_does_not_trust_forwarded_addresses_from_anyone():
    root = os.path.join(os.path.dirname(__file__), "..", "..")
    dockerfile = open(os.path.join(root, "Dockerfile"), encoding="utf-8").read()
    command = next(line for line in dockerfile.splitlines() if line.startswith("CMD"))
    assert "--forwarded-allow-ips" not in command and "--proxy-headers" not in command
