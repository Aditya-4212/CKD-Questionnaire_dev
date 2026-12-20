from datetime import datetime, timezone

from sqlalchemy import JSON, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    full_name: Mapped[str] = mapped_column(String(120), default="")
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(16))  # admin | field
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Session(Base):
    """One signed-in device. The login token itself is a signed JWT; this row holds the SHA-256 of its unique id
    (jti), so signing out or deactivating an account ends the login at once instead of when the token expires."""
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime]
    user: Mapped[User] = relationship()


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    filename: Mapped[str] = mapped_column(String(300))
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    source_url: Mapped[str] = mapped_column(String(500), default="")
    # Source details, so questions can be traced to the right official edition.
    issuer: Mapped[str] = mapped_column(String(300), default="")
    publication_year: Mapped[str] = mapped_column(String(40), default="")
    edition: Mapped[str] = mapped_column(String(120), default="")
    jurisdiction: Mapped[str] = mapped_column(String(120), default="")
    canonical_status: Mapped[str] = mapped_column(String(12), default="current")  # current | superseded
    superseded_by: Mapped[int | None] = mapped_column(ForeignKey("documents.id"), nullable=True)
    page_count: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(20), default="extracted")
    message: Mapped[str] = mapped_column(Text, default="")
    uploaded_at: Mapped[datetime] = mapped_column(default=now)
    pages: Mapped[list["Page"]] = relationship(cascade="all, delete-orphan", order_by="Page.number")


class Page(Base):
    __tablename__ = "pages"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    number: Mapped[int]  # 1-based position of the page in the PDF file
    printed_label: Mapped[str] = mapped_column(String(20), default="")  # page number printed on the page, if found
    text: Mapped[str] = mapped_column(Text)
    relevance: Mapped[int] = mapped_column(default=0)


class Domain(Base):
    __tablename__ = "domains"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)


class Evidence(Base):
    __tablename__ = "evidence"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), index=True)
    domain_id: Mapped[int] = mapped_column(ForeignKey("domains.id"))
    page_number: Mapped[int]  # position in the PDF file
    printed_page: Mapped[str] = mapped_column(String(20), default="")  # number printed on the page (detected or entered)
    page_confirmed: Mapped[bool] = mapped_column(default=False)  # a reviewer checked quote + printed page against the PDF
    quote: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=now)
    document: Mapped[Document] = relationship()
    domain: Mapped[Domain] = relationship()


class Variable(Base):
    __tablename__ = "variables"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    definition: Mapped[str] = mapped_column(Text)
    measurement: Mapped[str] = mapped_column(Text)
    domain_id: Mapped[int] = mapped_column(ForeignKey("domains.id"))
    status: Mapped[str] = mapped_column(String(12), default="suggested")
    origin: Mapped[str] = mapped_column(String(12), default="manual")
    evidence_ids: Mapped[list] = mapped_column(JSON, default=list)
    domain: Mapped[Domain] = relationship()


class Question(Base):
    __tablename__ = "questions"
    id: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    response_type: Mapped[str] = mapped_column(String(16), default="yes_no")  # yes_no | number | single_choice | scale
    # single_choice: the answer options; scale: the label of each point (1..n). Answers store the 1-based position.
    options: Mapped[list] = mapped_column(JSON, default=list)
    allow_dont_know: Mapped[bool] = mapped_column(default=True)
    allow_na: Mapped[bool] = mapped_column(default=False)
    reverse_scored: Mapped[bool] = mapped_column(default=False)  # True: "No" is the favourable answer
    respondent_group: Mapped[str] = mapped_column(String(32))
    # Language the question is written in (i18n.LANGUAGES). Generated directly in it, not translated.
    language: Mapped[str] = mapped_column(String(8), default="en")
    # For questions not in English: what the question and its options mean, so a researcher who does not
    # read the language can review it. Never shown to respondents.
    text_en: Mapped[str] = mapped_column(Text, default="")
    purpose: Mapped[str] = mapped_column(Text, default="")
    variable_id: Mapped[int] = mapped_column(ForeignKey("variables.id"))
    evidence_id: Mapped[int | None] = mapped_column(ForeignKey("evidence.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="draft")  # draft | approved | rejected
    origin: Mapped[str] = mapped_column(String(12), default="manual")  # ai | manual
    created_at: Mapped[datetime] = mapped_column(default=now)
    variable: Mapped[Variable] = relationship()
    evidence: Mapped[Evidence | None] = relationship()

    @property
    def code(self) -> str:
        return f"Q{self.id:04d}"


class Questionnaire(Base):
    __tablename__ = "questionnaires"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    respondent_group: Mapped[str] = mapped_column(String(32))
    language: Mapped[str] = mapped_column(String(8), default="en")  # all its questions are in this language
    consent_text: Mapped[str] = mapped_column(Text)
    question_ids: Mapped[list] = mapped_column(JSON, default=list)
    study_id: Mapped[int | None] = mapped_column(nullable=True)  # the study it was generated for, if any
    created_at: Mapped[datetime] = mapped_column(default=now)
    versions: Mapped[list["Version"]] = relationship(order_by="Version.number", back_populates="questionnaire")


class Version(Base):
    """A published, immutable snapshot of a questionnaire."""
    __tablename__ = "questionnaire_versions"
    __table_args__ = (UniqueConstraint("questionnaire_id", "number"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    questionnaire_id: Mapped[int] = mapped_column(ForeignKey("questionnaires.id"))
    number: Mapped[int]
    title: Mapped[str] = mapped_column(String(200))
    respondent_group: Mapped[str] = mapped_column(String(32))
    language: Mapped[str] = mapped_column(String(8), default="en")
    consent_text: Mapped[str] = mapped_column(Text)
    questions: Mapped[list] = mapped_column(JSON)
    approved_by: Mapped[str] = mapped_column(String(120))
    approval_note: Mapped[str] = mapped_column(Text, default="")
    # False when the admin published with "Publish without full review": some questions were not reviewed.
    reviewed: Mapped[bool] = mapped_column(default=True)
    published_at: Mapped[datetime] = mapped_column(default=now)
    questionnaire: Mapped[Questionnaire] = relationship(back_populates="versions")


class Assignment(Base):
    __tablename__ = "assignments"
    __table_args__ = (UniqueConstraint("user_id", "version_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    version_id: Mapped[int] = mapped_column(ForeignKey("questionnaire_versions.id"))
    active: Mapped[bool] = mapped_column(default=True)
    user: Mapped[User] = relationship()
    version: Mapped[Version] = relationship()


class PublicFormLink(Base):
    __tablename__ = "public_form_links"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("questionnaire_versions.id"))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    active: Mapped[bool] = mapped_column(default=True)
    expires_at: Mapped[datetime | None] = mapped_column(nullable=True)
    max_responses: Mapped[int | None] = mapped_column(nullable=True)
    # The link itself ("/survey/<token>"), kept so the Publish page can always show it (v25 and later links).
    share_path: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=now)
    version: Mapped[Version] = relationship()
    creator: Mapped[User] = relationship()


class Respondent(Base):
    __tablename__ = "respondents"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True)  # anonymous ID
    category: Mapped[str] = mapped_column(String(32))
    setting: Mapped[str] = mapped_column(String(16), default="not_recorded")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=now)


class Consent(Base):
    __tablename__ = "consents"
    id: Mapped[int] = mapped_column(primary_key=True)
    respondent_id: Mapped[int] = mapped_column(ForeignKey("respondents.id", ondelete="CASCADE"))
    version_id: Mapped[int] = mapped_column(ForeignKey("questionnaire_versions.id"))
    given: Mapped[bool]
    method: Mapped[str] = mapped_column(String(10))  # verbal | written | online
    recorded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # ODK Collect: the instanceID of an imported refusal (consent not given), so it is never imported twice.
    external_id: Mapped[str | None] = mapped_column(String(80), unique=True, index=True, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(default=now)


class Survey(Base):
    __tablename__ = "surveys"
    id: Mapped[int] = mapped_column(primary_key=True)
    respondent_id: Mapped[int] = mapped_column(ForeignKey("respondents.id", ondelete="CASCADE"))
    version_id: Mapped[int] = mapped_column(ForeignKey("questionnaire_versions.id"))
    field_worker_id: Mapped[int] = mapped_column(ForeignKey("users.id"))  # creator for public-link records; see collection_mode
    collection_mode: Mapped[str] = mapped_column(String(16), default="field_worker")  # field_worker | public_link | odk
    public_link_id: Mapped[int | None] = mapped_column(ForeignKey("public_form_links.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft | submitted
    # Where the interview took place (optional, WGS84 degrees). On PostgreSQL with PostGIS the database also keeps
    # a geography point built from these two columns (see migrations), used for distance and area queries.
    latitude: Mapped[float | None] = mapped_column(nullable=True)
    longitude: Mapped[float | None] = mapped_column(nullable=True)
    location_accuracy: Mapped[float | None] = mapped_column(nullable=True)  # metres, as reported by the phone
    # ODK Collect submissions: the ODK instanceID, so importing the same submissions twice adds nothing.
    external_id: Mapped[str | None] = mapped_column(String(80), unique=True, index=True, nullable=True)
    started_at: Mapped[datetime] = mapped_column(default=now)
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)
    submitted_at: Mapped[datetime | None] = mapped_column(nullable=True)
    respondent: Mapped[Respondent] = relationship()
    version: Mapped[Version] = relationship()
    field_worker: Mapped[User] = relationship()
    answers: Mapped[list["Answer"]] = relationship(cascade="all, delete-orphan")
    observations: Mapped[list["Observation"]] = relationship(cascade="all, delete-orphan")

    @property
    def collected_by(self) -> str:
        """Who collected it, as shown on screens and in exports."""
        if self.collection_mode == "public_link":
            return "Public link"
        if self.collection_mode == "odk" and self.field_worker.role != "field":
            return "ODK Collect"  # imported, and the ODK username matched no field worker
        return self.field_worker.username


class Answer(Base):
    __tablename__ = "responses"
    __table_args__ = (UniqueConstraint("survey_id", "question_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("surveys.id", ondelete="CASCADE"))
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"))
    value: Mapped[str] = mapped_column(String(20))  # yes | no | dont_know | na | <number>


class Observation(Base):
    __tablename__ = "observations"
    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("surveys.id", ondelete="CASCADE"))
    text: Mapped[str] = mapped_column(Text)
    recorded_at: Mapped[datetime] = mapped_column(default=now)


class Run(Base):
    """One recorded run of the pipeline (upload, questionnaire generation or evidence extraction), step by step.

    Shown on the Processing steps page. document_id is a plain number (no foreign key) so deleting a document
    keeps its history; document_title is a copy for the same reason.
    """
    __tablename__ = "pipeline_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))  # upload | questionnaire | evidence
    document_id: Mapped[int | None] = mapped_column(nullable=True, index=True)
    document_title: Mapped[str] = mapped_column(String(300), default="")
    language: Mapped[str] = mapped_column(String(8), default="")
    status: Mapped[str] = mapped_column(String(10), default="running")  # running | done | error | stopped
    summary: Mapped[str] = mapped_column(Text, default="")
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    steps: Mapped[list] = mapped_column(JSON, default=list)
    started_at: Mapped[datetime] = mapped_column(default=now)
    finished_at: Mapped[datetime | None] = mapped_column(nullable=True)


class GeneratedQuestion(Base):
    """Every question Gemini suggested in every questionnaire generation, kept or not (the Generation history page).

    outcome is what the app's checks decided at the time (kept | reused | rejected, with reason); question_id points
    to the saved question when there is one, so its current review status can be shown. Plain numbers, no foreign
    keys, so the history survives deleting a document or question.
    """
    __tablename__ = "generated_questions"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int | None] = mapped_column(nullable=True, index=True)
    document_id: Mapped[int | None] = mapped_column(nullable=True, index=True)
    document_title: Mapped[str] = mapped_column(String(300), default="")
    language: Mapped[str] = mapped_column(String(8), default="en")
    fresh: Mapped[bool] = mapped_column(default=False)  # asked for new suggestions (not the saved answer)
    position: Mapped[int] = mapped_column(default=0)  # order in Gemini's answer
    text: Mapped[str] = mapped_column(Text)
    text_en: Mapped[str] = mapped_column(Text, default="")
    response_type: Mapped[str] = mapped_column(String(16), default="yes_no")
    options: Mapped[list] = mapped_column(JSON, default=list)
    allow_dont_know: Mapped[bool] = mapped_column(default=True)
    allow_na: Mapped[bool] = mapped_column(default=False)
    page: Mapped[int] = mapped_column(default=0)
    quote: Mapped[str] = mapped_column(Text, default="")
    variable_name: Mapped[str] = mapped_column(String(120), default="")
    variable_definition: Mapped[str] = mapped_column(Text, default="")
    measurement: Mapped[str] = mapped_column(Text, default="")
    domain: Mapped[str] = mapped_column(String(120), default="")
    purpose: Mapped[str] = mapped_column(Text, default="")
    outcome: Mapped[str] = mapped_column(String(10))  # kept | reused | rejected
    reason: Mapped[str] = mapped_column(Text, default="")
    question_id: Mapped[int | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Study(Base):
    """A research study: the topic the researcher typed, what Gemini understood about it, its documents and its
    questionnaire. The simple 5-step screens work on one study at a time."""
    __tablename__ = "studies"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    topic: Mapped[str] = mapped_column(Text)  # research area, e.g. "Chronic Kidney Disease (CKD)"
    focus: Mapped[str] = mapped_column(Text, default="")  # specific focus, e.g. "UACR testing"
    context: Mapped[str] = mapped_column(Text, default="")  # anything else: place, population, aim
    respondent_group: Mapped[str] = mapped_column(String(32), default="patient")
    language: Mapped[str] = mapped_column(String(8), default="en")
    understanding: Mapped[dict] = mapped_column(JSON, default=dict)  # concepts, variables, themes, search words
    understood_for: Mapped[str] = mapped_column(Text, default="")  # topic text the understanding was made for
    questionnaire_id: Mapped[int | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=now)


class StudyDocument(Base):
    """A document used by a study, with what Gemini found in it for this topic (shown on the Documents step)."""
    __tablename__ = "study_documents"
    __table_args__ = (UniqueConstraint("study_id", "document_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    study_id: Mapped[int] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    insight: Mapped[dict] = mapped_column(JSON, default=dict)
    insight_status: Mapped[str] = mapped_column(String(10), default="waiting")  # waiting|running|done|error
    insight_message: Mapped[str] = mapped_column(Text, default="")
    insight_for: Mapped[str] = mapped_column(Text, default="")  # topic text the insight was made for
    run_id: Mapped[int | None] = mapped_column(nullable=True)
    added_at: Mapped[datetime] = mapped_column(default=now)
    document: Mapped["Document"] = relationship()
