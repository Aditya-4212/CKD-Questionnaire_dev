"""Unauthenticated participant form endpoints. Public links are unguessable and revocable."""
import hashlib
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DB

from ..database import get_db
from ..models import Answer, Consent, PublicFormLink, Respondent, Survey, now
from .field import ALPHABET, Location, apply_location, version_out
from ..services.answers import valid
import secrets

router = APIRouter(prefix="/api/public", tags=["public participant forms"])


def digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def active_link(token: str, db: DB) -> PublicFormLink:
    link = db.query(PublicFormLink).filter_by(token_hash=digest(token)).first()
    if not link or not link.active:
        raise HTTPException(404, "This form link is invalid or has been disabled")
    if link.expires_at and link.expires_at < now():
        raise HTTPException(410, "This form link has expired")
    submitted = db.query(Survey).filter(Survey.public_link_id == link.id, Survey.status == "submitted").count()
    if link.max_responses is not None and submitted >= link.max_responses:
        raise HTTPException(410, "This form has reached its response limit")
    return link


@router.get("/forms/{token}")
def get_form(token: str, db: DB = Depends(get_db)):
    link = active_link(token, db)
    return version_out(link.version)


class PublicSubmission(BaseModel):
    consent_given: bool
    setting: Literal["rural", "urban", "tribal", "not_recorded"] = "not_recorded"
    answers: dict[int, str] = Field(default_factory=dict)
    observation: str = Field(default="", max_length=2000)
    location: Location | None = None  # only when the participant chose to share it


@router.post("/forms/{token}/submit")
def submit_form(token: str, body: PublicSubmission, db: DB = Depends(get_db)):
    link = active_link(token, db)
    version = link.version
    if body.location is not None:
        from ..services import geo
        try:
            geo.check_location(body.location.latitude, body.location.longitude, body.location.accuracy)
        except ValueError as e:
            raise HTTPException(400, str(e))
    code = "R-" + "".join(secrets.choice(ALPHABET) for _ in range(6))
    while db.query(Respondent).filter_by(code=code).first():
        code = "R-" + "".join(secrets.choice(ALPHABET) for _ in range(6))
    respondent = Respondent(code=code, category=version.respondent_group, setting=body.setting,
                            created_by=link.created_by)
    db.add(respondent)
    db.flush()
    db.add(Consent(respondent_id=respondent.id, version_id=version.id, given=body.consent_given,
                   method="online", recorded_by=link.created_by))
    if not body.consent_given:
        db.commit()
        return {"consent_declined": True, "respondent_code": code}

    questions = {q["id"]: q for q in version.questions}
    for qid, value in body.answers.items():
        if qid not in questions or not valid(questions[qid], value):
            raise HTTPException(400, "One or more answers are invalid")
    missing = [str(i) for i, q in enumerate(version.questions, 1) if q["id"] not in body.answers]
    if missing:
        raise HTTPException(400, f"Please answer question(s) {', '.join(missing)} before submitting")

    survey = Survey(respondent_id=respondent.id, version_id=version.id, field_worker_id=link.created_by,
                    collection_mode="public_link", public_link_id=link.id, status="submitted",
                    submitted_at=now())
    apply_location(survey, body.location)
    survey.answers.extend(Answer(question_id=qid, value=value) for qid, value in body.answers.items())
    if body.observation.strip():
        from ..models import Observation
        survey.observations.append(Observation(text=body.observation.strip()))
    db.add(survey)
    db.commit()
    return {"submitted": True, "respondent_code": code}
