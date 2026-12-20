from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
import mimetypes

# Phones read the app's install details from manifest.webmanifest; give it its proper type.
mimetypes.add_type("application/manifest+json", ".webmanifest")
from fastapi.staticfiles import StaticFiles

from . import config
from .auth import local_admin
from .database import SessionLocal, engine, migrate
from .models import Document, Domain, Evidence, Page, Run, StudyDocument
from .services import geo, pdf
from .routers import admin, auth, field, public, studies


@asynccontextmanager
async def lifespan(_: FastAPI):
    migrate()  # create or upgrade the database schema (Alembic, backend/migrations)
    if not config.IS_SQLITE:
        with engine.begin() as conn:
            geo.ensure_postgis(conn)  # PostGIS installed after the database was made: start using it now
    with SessionLocal() as db:
        if not db.query(Domain).count():
            db.add_all(Domain(name=n) for n in config.DEFAULT_DOMAINS)
        # An analysis cut off by a restart would otherwise look "running" for ever.
        for d in db.query(Document).filter(Document.status == "analysing"):
            d.status, d.message = "error", "Interrupted by a restart. Run the analysis again."
        # A generation or upload cut off by a restart: show it as interrupted, not running for ever.
        for r in db.query(Run).filter(Run.status == "running"):
            r.status, r.summary = "error", (r.summary + " · " if r.summary else "") + "Interrupted by a restart"
        db.commit()
        backfill_printed_pages(db)
        studies.create_first_study(db)  # existing CKD/UACR work becomes the first study
        for sd in db.query(StudyDocument).filter(StudyDocument.insight_status.in_(("waiting", "running"))):
            if sd.insight_status == "running":  # cut off by a restart
                sd.insight_status, sd.insight_message = "error", "Interrupted by a restart. Press “Read again”."
        db.commit()
        if not config.login_required():
            local_admin(db)  # create it once now, not in the first burst of page requests
    yield


def backfill_printed_pages(db) -> None:
    """Documents uploaded before printed page detection existed: detect it once, and copy it to their evidence."""
    todo = {p.document_id for p in db.query(Page).filter(Page.printed_label.is_(None))}
    for doc_id in todo:
        doc = db.get(Document, doc_id)
        labels = {}
        stored = config.UPLOAD_DIR / f"{doc.sha256}.pdf"
        if stored.exists():
            try:
                labels = {i: label for i, (_, label) in enumerate(pdf.extract_pages_with_labels(stored.read_bytes()), 1)}
            except Exception:
                labels = {}
        for page in doc.pages:
            if page.printed_label is None:
                page.printed_label = labels.get(page.number) or pdf.guess_printed_page(page.text)
        for e in db.query(Evidence).filter(Evidence.document_id == doc_id, Evidence.printed_page == ""):
            match = next((p for p in doc.pages if p.number == e.page_number), None)
            e.printed_page = (match.printed_label if match else "") or ""
    db.commit()


app = FastAPI(title="CKD-UACR Research and Field Survey", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(studies.router)  # before admin: /api/admin/studies/...
app.include_router(admin.router)
app.include_router(field.router)
app.include_router(public.router)

if config.FRONTEND_DIST.is_dir():
    # StaticFiles does not provide a general SPA fallback for arbitrary paths.
    # Serve index.html explicitly so /survey/<token> can boot the React public form.
    @app.get("/survey/{token}", include_in_schema=False)
    def public_form_page(token: str):
        return FileResponse(config.FRONTEND_DIST / "index.html")

    app.mount("/", StaticFiles(directory=config.FRONTEND_DIST, html=True), name="frontend")
else:
    @app.get("/", response_class=HTMLResponse)
    def missing():
        return "<p>Frontend not built. Run <code>npm install</code> and <code>npm run build</code> in frontend/.</p>"
