"""ODK Central (optional): send a published questionnaire to the project, and fetch its submissions.

Set ODK_CENTRAL_URL, ODK_CENTRAL_EMAIL, ODK_CENTRAL_PASSWORD and ODK_CENTRAL_PROJECT_ID in backend/.env. Use a
Central web user that is a Project Manager of that project. The password stays on the server; it is never sent to
the browser. Without these settings, the XLSForm download and CSV import do the same job by hand.
API reference: https://docs.getodk.org/central-api/
"""
from __future__ import annotations

import httpx

from .. import config

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class CentralError(Exception):
    pass


def configured() -> bool:
    s = config.odk_settings()
    return bool(s["url"] and s["email"] and s["password"] and s["project_id"])


def _client() -> tuple[httpx.Client, str]:
    s = config.odk_settings()
    if not configured():
        raise CentralError("ODK Central is not set up. Add ODK_CENTRAL_URL, ODK_CENTRAL_EMAIL, ODK_CENTRAL_PASSWORD "
                           "and ODK_CENTRAL_PROJECT_ID to backend/.env")
    client = httpx.Client(base_url=s["url"] + "/v1", timeout=60)
    try:
        r = client.post("/sessions", json={"email": s["email"], "password": s["password"]})
    except httpx.HTTPError as e:
        client.close()
        raise CentralError(f"Cannot reach ODK Central at {s['url']}: {e}") from e
    if r.status_code != 200:
        client.close()
        raise CentralError("ODK Central refused the email or password in backend/.env")
    client.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return client, s["project_id"]


def _check(r: httpx.Response, what: str) -> httpx.Response:
    if r.status_code >= 400:
        try:
            message = r.json().get("message", "")
        except ValueError:
            message = r.text[:200]
        raise CentralError(f"ODK Central could not {what} ({r.status_code}): {message}")
    return r


def publish_form(xlsx: bytes, xml_form_id: str, version: str) -> dict:
    """Create the form on Central and publish it; if it exists, upload it as a new draft and publish that."""
    client, project = _client()
    try:
        exists = client.get(f"/projects/{project}/forms/{xml_form_id}")
        headers = {"Content-Type": XLSX, "X-XlsForm-FormId-Fallback": xml_form_id}
        if exists.status_code == 404:
            _check(client.post(f"/projects/{project}/forms", params={"publish": "true", "ignoreWarnings": "true"},
                               content=xlsx, headers=headers), "create the form")
            return {"form_id": xml_form_id, "created": True}
        _check(exists, "look up the form")
        _check(client.post(f"/projects/{project}/forms/{xml_form_id}/draft", params={"ignoreWarnings": "true"},
                           content=xlsx, headers=headers), "upload the new draft")
        r = client.post(f"/projects/{project}/forms/{xml_form_id}/draft/publish", params={"version": version})
        if r.status_code == 409:  # this version string is already published: same form, nothing to do
            client.delete(f"/projects/{project}/forms/{xml_form_id}/draft")
            return {"form_id": xml_form_id, "created": False, "unchanged": True}
        _check(r, "publish the form")
        return {"form_id": xml_form_id, "created": False}
    finally:
        client.close()


def fetch_submissions(xml_form_id: str, page_size: int = 500) -> list[dict]:
    """Every submission of the form (OData JSON), all pages."""
    client, project = _client()
    rows: list[dict] = []
    try:
        skip = 0
        while True:
            r = _check(client.get(f"/projects/{project}/forms/{xml_form_id}.svc/Submissions",
                                  params={"$top": page_size, "$skip": skip, "$count": "true"}),
                       "list the submissions")
            batch = r.json().get("value", [])
            rows.extend(batch)
            if len(batch) < page_size:
                return rows
            skip += page_size
    finally:
        client.close()
