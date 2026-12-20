"""Field worker API. A field worker sees only their own assignments and surveys."""
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DB

from .. import auth, config, i18n
from ..database import get_db
from ..models import Answer, Assignment, Consent, Observation, Respondent, Survey, User, Version, now
from ..services import geo
from ..services.answers import valid

router = APIRouter(prefix="/api/field", tags=["field"])
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def version_out(v: Version) -> dict:
    # Field workers get the question text only: no evidence, scoring or research notes.
    keys = ("id", "code", "text", "response_type", "allow_dont_know", "allow_na", "domain")
    # .get: versions published before answer options existed have no "options" key
    return {"version_id": v.id, "title": v.title, "number": v.number, "respondent_group": v.respondent_group,
            "group_label": config.RESPONDENT_GROUPS[v.respondent_group], "consent_text": v.consent_text,
            # The respondent's screens are shown in the questionnaire's language: the app's own words too.
            "language": v.language or "en", "language_label": i18n.label(v.language or "en"),
            "ui": i18n.ui(v.language or "en"),
            "questions": [{**{k: q[k] for k in keys}, "options": q.get("options") or []} for q in v.questions]}


def assigned(db: DB, user: User, version_id: int) -> Version:
    a = db.query(Assignment).filter_by(user_id=user.id, version_id=version_id, active=True).first()
    if not a:
        raise HTTPException(403, "This questionnaire is not assigned to you")
    return a.version


def own_survey(db: DB, user: User, survey_id: int) -> Survey:
    s = db.get(Survey, survey_id)
    if not s or s.field_worker_id != user.id:
        raise HTTPException(404, "Survey not found")
    return s


@router.get("/assignments")
def assignments(user: User = Depends(auth.require_field), db: DB = Depends(get_db)):
    rows = db.query(Assignment).filter_by(user_id=user.id, active=True).all()
    return [version_out(a.version) for a in rows]


class Location(BaseModel):
    """Where the interview took place, from the phone's GPS (optional). Accuracy in metres."""
    latitude: float | None = None
    longitude: float | None = None
    # Laptops without GPS can report city-level readings (over 100 km); keep them rather than refuse the save.
    accuracy: float | None = Field(default=None, ge=0, le=20_000_000)


def apply_location(survey: Survey, loc: Location | None) -> None:
    if loc is None:
        return
    try:
        geo.check_location(loc.latitude, loc.longitude, loc.accuracy)
    except ValueError as e:
        raise HTTPException(400, str(e))
    survey.latitude, survey.longitude = loc.latitude, loc.longitude
    survey.location_accuracy = loc.accuracy if loc.latitude is not None else None


class StartIn(BaseModel):
    version_id: int
    setting: Literal["rural", "urban", "tribal", "not_recorded"] = "not_recorded"
    consent_given: bool
    consent_method: Literal["verbal", "written"]
    location: Location | None = None


@router.post("/surveys")
def start(body: StartIn, user: User = Depends(auth.require_field), db: DB = Depends(get_db)):
    """Registers an anonymous respondent and records consent. No consent means no survey."""
    version = assigned(db, user, body.version_id)
    if body.location is not None:
        try:
            geo.check_location(body.location.latitude, body.location.longitude, body.location.accuracy)
        except ValueError as e:
            raise HTTPException(400, str(e))
    while True:
        code = "R-" + "".join(secrets.choice(ALPHABET) for _ in range(6))
        if not db.query(Respondent).filter_by(code=code).first():
            break
    r = Respondent(code=code, category=version.respondent_group, setting=body.setting, created_by=user.id)
    db.add(r)
    db.flush()
    db.add(Consent(respondent_id=r.id, version_id=version.id, given=body.consent_given,
                   method=body.consent_method, recorded_by=user.id))
    survey = None
    if body.consent_given:
        survey = Survey(respondent_id=r.id, version_id=version.id, field_worker_id=user.id)
        apply_location(survey, body.location)
        db.add(survey)
    db.commit()
    return {"respondent_code": code, "survey_id": survey.id if survey else None}


def survey_summary(s: Survey) -> dict:
    return {"id": s.id, "respondent_code": s.respondent.code, "title": s.version.title,
            "number": s.version.number, "status": s.status, "answered": len(s.answers),
            "total": len(s.version.questions), "updated_at": s.updated_at.isoformat() + "Z",
            "submitted_at": s.submitted_at.isoformat() + "Z" if s.submitted_at else None,
            "location": location_out(s)}


def location_out(s: Survey) -> dict | None:
    if s.latitude is None:
        return None
    return {"latitude": s.latitude, "longitude": s.longitude, "accuracy": s.location_accuracy}


@router.get("/surveys")
def history(user: User = Depends(auth.require_field), db: DB = Depends(get_db)):
    rows = db.query(Survey).filter_by(field_worker_id=user.id).order_by(Survey.updated_at.desc())
    return [survey_summary(s) for s in rows]


@router.get("/surveys/{survey_id}")
def read(survey_id: int, user: User = Depends(auth.require_field), db: DB = Depends(get_db)):
    s = own_survey(db, user, survey_id)
    return {**survey_summary(s), "questionnaire": version_out(s.version),
            "answers": {a.question_id: a.value for a in s.answers},
            "observation": s.observations[0].text if s.observations else ""}


class SaveIn(BaseModel):
    answers: dict[int, str]
    observation: str = Field(default="", max_length=2000)
    submit: bool = False
    # Leave out to keep the location already recorded; send {} (both empty) to remove it.
    location: Location | None = None


@router.put("/surveys/{survey_id}")
def save(survey_id: int, body: SaveIn, user: User = Depends(auth.require_field), db: DB = Depends(get_db)):
    s = own_survey(db, user, survey_id)
    if s.status == "submitted":
        raise HTTPException(409, "Submitted surveys cannot be changed")
    assigned(db, user, s.version_id)
    questions = {q["id"]: q for q in s.version.questions}
    for qid, value in body.answers.items():
        if qid not in questions or not valid(questions[qid], value):
            raise HTTPException(400, "Invalid answer")
    if body.submit:
        missing = [str(i) for i, q in enumerate(s.version.questions, 1) if q["id"] not in body.answers]
        if missing:
            raise HTTPException(400, f"Please answer question(s) {', '.join(missing)} before submitting")
    apply_location(s, body.location)
    s.answers.clear()
    s.observations.clear()
    db.flush()
    s.answers.extend(Answer(question_id=k, value=v) for k, v in body.answers.items())
    if body.observation.strip():
        s.observations.append(Observation(text=body.observation.strip()))
    s.updated_at = now()
    if body.submit:
        s.status, s.submitted_at = "submitted", now()
    db.commit()
    return survey_summary(s)
