# Research Questionnaires

Create a research questionnaire on **any topic** in five steps, then collect answers by link, through field workers in
the app, or offline with **ODK Collect**.

## Install on a phone

Open the app's `https://` address on the phone (the online address, e.g. Railway). On **Android** (Chrome) tap
**Install app** in the top bar or under the sign-in box. On **iPhone/iPad** (Safari) tap **Install app** and follow
the two steps (Share → Add to Home Screen). It then opens from the home screen like an app. Updates arrive by
themselves when the online app is updated.

## Tech stack (version 22)

| Part | Technology |
|---|---|
| Frontend | React 19 + **TypeScript** (strict), built with Vite |
| Styling | Tailwind CSS 4 |
| Backend | Python + FastAPI, served by Uvicorn |
| API | REST (JSON), documented at `/docs` while the app runs |
| Data validation | Pydantic |
| ORM | SQLAlchemy 2 |
| Database | **PostgreSQL** + **PostGIS** on a server; **SQLite** on your own computer (no setup) |
| Database migrations | **Alembic** (run automatically at startup) |
| Authentication | **JWT** (signed login tokens, revocable sessions, roles from the database) |
| Field data collection | The app's own Field portal (online) and **ODK Collect** (offline) via **XLSForm** |
| Maps | Leaflet + OpenStreetMap; distance search in PostGIS (or in Python on SQLite) |
| Printable reports | **Jinja2** templates |
| Excel | OpenPyXL (+ pandas, SciPy for the statistics) |
| AI | Google Gemini (question generation) |
| Deployment | **Docker** + Docker Compose (app + PostGIS) |
| Version control | **Git** + GitHub, with GitHub Actions CI |

Nothing in the five-step flow below changed: every feature of version 21 works as before. The new parts are added
around it (see [CHANGES.md](CHANGES.md)).

1. **Topic**: type your research area (e.g. Chronic Kidney Disease) and, if you like, a specific focus (e.g. UACR
   testing). The app explains back what it understood: key ideas, how they connect, what the questions could measure.
2. **Documents** (optional): upload PDFs, Word or text files. For each one you see the extracted text page by page,
   the pages about your topic, and the key findings, concepts and variables Gemini found, with quotes checked against
   the page. Pages without readable text are reported, not skipped silently.
3. **Generate**: choose how many questions and the language. Questions are Yes/No by default, simple enough to read
   aloud, in a sensible order, with repeats removed.
4. **Review**: edit, add, delete, reorder, or ask the AI to rewrite one question. Sources are shown but checking them
   is optional.
5. **Publish & collect**: one clinical review (a named reviewer confirms), then a participant link is made at once.
   Field workers sign in with their own password and record interviews. See responses and download Excel.

**Studies** is the first item in the left sidebar and the page the app opens on; the five steps open there too. The
detailed tools (evidence, variables, generation history, processing steps, charts) are further down the same sidebar.

Gemini use per study: 1 request to understand the topic, 1 per document, 1 to generate (plus 1 per AI rewrite).
Answers are saved, so repeating a step costs nothing. Requests are spaced to stay under the free tier's per-minute
limit (`GEMINI_REQUESTS_PER_MINUTE` in `backend/.env`, default 5), and when the daily limit is used up the app says so
instead of retrying.

## Run it in VS Code

You need **Python 3.10 or newer** (https://www.python.org/downloads/ — on Windows tick "Add python.exe to PATH").
Node.js is **not** needed just to run the app: the frontend is already built.

1. Unzip, then in VS Code use **File → Open Folder** and choose `ckd-uacr-app`.
2. Open **Terminal → New Terminal** and run the commands for your system.

Windows (PowerShell):

    py -m venv .venv
    .venv\Scripts\python.exe -m pip install -r backend\requirements.txt
    copy backend\.env.example backend\.env
    .venv\Scripts\python.exe run.py

macOS / Linux:

    python3 -m venv .venv
    .venv/bin/python -m pip install -r backend/requirements.txt
    cp backend/.env.example backend/.env
    .venv/bin/python run.py

3. Open http://127.0.0.1:8000. The first time, create the administrator account (see Logins), then sign in.
   Field workers open http://<this computer>:8000/#field and sign in with the password you give them.
4. Stop the app with Ctrl+C. Next time only the last command is needed.

## Rebuild the frontend after changing frontend source code

The checked-in `frontend/dist` folder is the production bundle served by FastAPI, and it is already built for this version. Rebuild it only if you edit files in `frontend/src`:

    cd frontend
    npm ci
    npm run build
    cd ..

Node.js 20.19+ or 22.12+ is required for this one-time build. After the build, starting the backend with `python run.py` does not require Node.js.


## Document-to-patient questionnaire generation

The Documents page now has a direct **Generate patient questionnaire** action for each uploaded PDF. It uses the document's readable CKD/UACR-relevant pages and asks Gemini to draft questions for **CKD patients**, not doctors or administrators. Each generated question must cite an exact source quote and page from that uploaded document; the backend verifies the quote against the extracted page text and discards unverified suggestions. The generated questionnaire and its questions remain drafts. Review the wording and evidence in **Questions**, approve or reject each question, then publish the questionnaire. AI-created measurement variables are internal analysis fields; they do not mean the questions are clinically validated. A qualified research/clinical reviewer and the relevant ethics approval are still required before real data collection.

If the uploaded PDF is scanned and contains no selectable text, the app reads it with OCR (Tesseract) while uploading, when Tesseract is installed (it is in the Docker image; on your own computer install `tesseract-ocr` and its language packs). The **Read scanned pages (OCR)** tick box beside the upload buttons switches this off. If the source does not support patient-answerable questions, the generator should return an explanatory error rather than inventing questions.

## Every generated question is kept: Generation history

Each time you generate from a PDF, every suggestion Gemini made is stored, whether the app kept it or rejected it.
**2 · Review → Generation history** lists them per PDF and per generation, with the reason for each rejection and your
own review decision. **Use this question** turns a rejected suggestion into a draft question. Tick **Ask for new
suggestions** beside Generate to get different questions from the same PDF (otherwise the saved answer is reused and
the questions are the same). **Download (Excel)** exports all suggestions.

## See what happened: Processing steps

**Behind the scenes → Processing steps** (bottom of the sidebar) lists every PDF upload, questionnaire generation and
evidence extraction. Open one to follow it step by step: the text read from each page and its CKD/UACR score, which
pages were sent to Gemini and why, how the text was cut to fit, the full prompt exactly as sent, Gemini's raw reply
(and whether it came from the saved answers), and the reason each suggested question was kept or rejected. Use it to
understand why a document gave few questions, or to show your supervisor exactly what the AI was given.

## Questionnaires in other languages

Beside **Generate patient questionnaire** on each document is a language box: English, Telugu, Hindi, Kannada,
Odia, Tamil, Bengali or Nepali. Gemini writes the questions, answer options, title and consent statement directly in
that language (not a translation of English). The source quote stays exactly as printed in the PDF, so page checks
work the same way. Each non-English question shows its **English meaning** for reviewers; respondents never see it.

- Generate once per language you need. Each language gives its own questionnaire, which you review and publish
  separately. Have a native speaker review the wording before approving; the English meaning helps the rest of the
  team follow along.
- A questionnaire holds questions in one language only. Use the **Language** filter on Review questions.
- Public links and the Field portal show the questionnaire in its language, including the buttons and consent tick
  box (edit those words in `backend/app/i18n.py`). **Download form (PDF)** prints it in that language.
- Exports include `language` and `question_english`. Variables are in English, so the same variable can be compared
  across languages ("Comparison by questionnaire language" on Analysis).
- Your ethics committee may ask how the questionnaires in each language were checked: keep a record of who reviewed each language.

## Logins

Login is **on** (version 23). Everyone signs in on the same screen; the app opens the right part for each person.

1. **First run:** on the computer that runs the app, open http://127.0.0.1:8000 and create the administrator
   (username, name, password). This works only on that computer. On a server use
   `python -m app.cli create-admin <name>` (see Logins (JWT) below).
2. **Field workers:** on **Fieldwork & links** (or the study's **Publish & collect** step) enter a username and press
   **Generate** for an easy-to-read password such as `mango-river-4827`, or type your own (the same password for
   several field workers is allowed). After **Add**, the sign-in details are shown once with **Copy details**:
   the app address, username and password. Lost? **Reset password** (with Generate) gives a new one and ends the old
   logins at once. **Deactivate** stops an account.
3. **Your own password:** the menu with your name (top right) → **Change my password**. Your other devices are
   signed out.
4. **Phones:** start the app with `python run.py --lan`; the sign-in details you give field workers then show the
   address phones use. On a server, set `CKD_FIELD_URL` (e.g. `https://survey.example.org`).

If a field worker's login ends in the middle of an interview (after 12 hours, or because you reset their password),
the answers not yet saved are kept on the phone: after signing in again, reopening the interview brings them back
until they are saved. They are deleted once saved, and on log out or hand-over.

**Giving a device to a field worker.** If you are signed in on a phone or laptop that a field worker will use:
**Fieldwork & links → Hand this device to <name>** (or your name menu → **Hand this device to a field worker**).
You are signed out of the researcher screens on that device, so the field worker cannot open them, and the sign-in
screen opens with their username filled in. They sign in with their password and collect interviews (credited to
them). To take the device back, they choose **Log out** and you sign in again. Your sign-in on other devices is not
affected.

**Trying the Field portal yourself:** the sidebar's **Field survey portal** asks for a field worker's sign-in while you
stay signed in as researcher (handy for checking a questionnaire on your own device).

To switch researcher login off on a single computer (for a demonstration only), start the app with
`CKD_LOGIN_ENABLED=0`. Field workers still sign in. (To go back to field workers picking their name from a list, set
`FIELD_LOGIN_REQUIRED = False` in `backend/app/config.py`.) An old `LOGIN_REQUIRED=…` left in `backend/.env` has no
effect. Never switch login off on a network other people can reach.

## Sidebar pages

| Sidebar | What it is for |
|---|---|
| Dashboard | What the app does, Upload documents, Open field survey, Test API key |
| Studies | Research studies: the five steps from topic to responses |
| Documents | Upload PDFs and watch each one being read; **Generate questionnaire** in English or one of seven Indian languages; everything else under **More**. Uploads and generations keep going when you open other pages: a bar at the bottom of every page shows them, and Documents shows them again when you come back |
| 1 · Evidence | Every quoted passage in one list; filter by document, domain or "not checked"; check printed pages |
| 1 · Variables | Approve/edit AI-suggested variables, link evidence, add domains |
| 2 · Review questions | Three-step review per question, bulk approve/reject, write or rewrite questions |
| 2 · Generation history | Every suggestion from every generation of each PDF, kept or rejected, with the reason; **Use this question** brings a rejected one back |
| Publish | Status of every questionnaire, preview, **Download** the form as PDF, Word or **Excel** (draft or live) and the **filled forms as Excel**, publish after one clinical review, duplicate, delete drafts |
| 4 · Fieldwork & links | Public links (expiry and response limit), **ODK Collect** (XLSForm download, import submissions, ODK Central), field workers, assignments |
| 4 · Responses | Every survey with filters; **All responses (Excel)**; click one to read its answers and location, **Print record**, **Download (Excel)**; erase a respondent who withdraws |
| Analysis & export | Filters; overview with confidence ranges; per question; group comparisons with statistical tests; relationships between two questions; tables; Excel/CSV; **Printable report**; **Locations (GeoJSON)** |
| Interview map | Where interviews took place (GPS), coloured by area type; click a point to list interviews within a distance; download GeoJSON |
| Processing steps | Each upload, generation and evidence extraction step by step: page text and scores, pages chosen, the exact prompt, Gemini's reply, and why each suggestion was kept or rejected |

The number beside a sidebar item is how many things there need attention.

## Add your Gemini key

1. Create a key at https://aistudio.google.com/apikey
2. Open `backend/.env` and paste it: `GEMINI_API_KEY=your-key`
3. Reload the Dashboard and press **Test Gemini**.

The key stays on your computer. Never put it in the frontend, share it or commit `.env`.
On the free tier Google may use what you send to improve its products. Send only public
documents. The app sends document text and question wording, never survey responses.

## Test every feature

| Step | Do this | You should see |
|---|---|---|
| 1 | Dashboard → Test Gemini | "Connected" and a list of models |
| 1b | Documents → **Extract evidence** (optional) | Passages appear on the Evidence page for page checks and variable linking |
| 2 | Documents → Upload a CKD/UACR PDF | Page count and CKD/UACR-relevant page count |
| 3 | On that document, select **Edit details** and fill in issuer, year/version, edition and source URL | Source details shown under the title |
| 4 | Select **Generate patient questionnaire** | AI creates a CKD-patient questionnaire draft from that document only; unsupported questions are rejected |
| 5 | Variables → approve the new AI-suggested variables (or edit/reject them) | Variables move from "suggested" to "approved" |
| 6 | Questions (or the Evidence page) → **Open PDF page**, check the quote, enter the printed page number → **Check page** | "page checked" badge |
| 7 | Questions → review wording and answer options → Approve or Reject | Only researcher-reviewed questions are approved |
| 8 | Publish → **Preview** → Publish | A frozen, approved questionnaire version. If some questions are not fully reviewed the button reads **Publish anyway** and warns first; rejected questions and superseded sources always block |
| 9 | On the version, **Share link / assign field workers →** → choose expiry and limit → Create link → Copy | Shareable participant form link (shown once) |
| 10 | Fieldwork & links → add a field worker → **+ Assign…** the same version | The worker sees it in the Field survey portal |
| 11 | Sidebar → **Field survey portal →** → pick the worker → New survey | A field-worker response (top bar **← Admin portal** goes back) |
| 12 | Open `/survey/<token>` in a private browser window, agree to consent and submit | Anonymous participant response in the same database |
| 13 | Responses → click a row | The answers, question by question |
| 14 | Analysis & export → Export Excel / CSV | Field-worker and public-link responses included; multiple-choice and rating answers in `choice_summary` |

## Use on phones (same Wi-Fi)

    .venv\Scripts\python.exe run.py --lan

Open the printed address on the phone. Allow Python through the firewall if asked.

GPS: phones share their location only with secure `https://` addresses, so **Record location** does not work on
the `http://` Wi-Fi address (the app says so). Everything else works. For GPS, use the app's online `https://`
address (Railway, Render or your own server).

**Limits to know before real fieldwork**
- Login is on. Keep it on (do not start with `CKD_LOGIN_ENABLED=0`) when using `--lan` with other people.
- `--lan` is plain HTTP, for testing on a trusted network. For real data collection, host it on a
  server with HTTPS (ask your institute).
- The app's own Field portal needs a connection to the server. For interviews **without signal**, use ODK Collect
  (see "ODK Collect" below): the same questionnaire, offline on Android phones, imported back afterwards.
- Public participant links are unguessable, stored as token hashes, expire after 30 days by default, and can be revoked from Fieldwork. Generating a replacement link disables the previous active link for that version.
- Public participant responses are recorded as `Public link` in survey monitoring and the export source column. The administrator who generated the link is retained as the technical creator for database referential integrity, not as the interviewer.
- Get ethics committee approval and use its consent wording. The public form is a data-collection tool, not a clinical diagnostic service.
- Back up the `data/` folder. The database is not encrypted.
- The database schema is managed by Alembic migrations, applied automatically at startup. A database made by
  version 21 or earlier is recognised and upgraded in place; existing data is kept (see "Database").
- Interview locations (GPS) can identify a household. They are optional, kept apart from the answers in exports (a
  `locations` sheet you can delete before sharing), and the map is for the study team only.

## Reviewing generated questions

After **Generate patient questionnaire**, click **Review these N questions →**. The Questions page opens on that batch.

- Each question has three steps: **1** approve its variable, **2** open the PDF page and **Check page**, **3** approve the question. A step turns green when done.
- Work through the **Needs review** tab until it is empty. The progress bar shows how many questions are ready.
- To act on many at once, tick them (or **Select all shown**) and use the bar at the bottom of the screen.
- **3. Publish** lists anything still blocking each questionnaire, and enables **Publish** once everything is ready.
- In a hurry? **Publish anyway** publishes before every check is done, after a warning you must confirm. The version is
  marked "not fully reviewed" and its approval note records how many questions were skipped. Approving selected
  questions whose source page is unchecked also asks "Approve without reviewing?" first.
- The number beside each sidebar item shows what still needs attention there.

## Review safeguards

- **CKD/UACR only.** Only pages that mention CKD or UACR terms are sent to Gemini. It is told to ask about the patient's path through kidney screening (awareness → advised → tested → result → referral → follow-up, plus delays, costs and barriers). Any question whose quote and wording have no CKD/UACR term is rejected. Each question is labelled **UACR** or **General CKD**, and the Questions page has a Topic filter.
- **AI-suggested variables start as "suggested".** Questions that use them cannot be approved until a researcher approves the variable.
- **Two page numbers.** "PDF page" is the page's position in the file and is exact. "Printed page" is the number printed on the page (from the PDF's page labels or the page footer). The app detects it where it can; the reviewer confirms or corrects it with **Check page**. A questionnaire cannot be published normally until every cited source page has been checked (only **Publish anyway**, with its warning and "not fully reviewed" mark, skips this).
- **Source editions.** Record issuer, year/version and edition on each document. Mark an older edition **superseded** (optionally naming the document that replaces it). Superseded editions stay in the app for the audit trail, but cannot be used to generate questions, and questions that cite them cannot be published.

## Answer types

| Type | Respondent sees | Stored as | Analysed in |
|---|---|---|---|
| Yes / No | Yes, No | `yes` / `no` | Yes/No tables, `favourable_percent` |
| Number | number box | the number | `numeric_summary` |
| Multiple choice (one answer) | one button per option | option number (`1`, `2`…) | `choice_summary` (count and % per option) |
| Rating scale (3–10 points) | numbered, labelled points | point number (`1` = lowest) | `choice_summary` and `numeric_summary` (mean rating) |

All types can also allow "Don't know" and "Not applicable". Exports include `response_label` (the option text) next to the stored code. Once a question is published, its type and answer options are frozen: create a new question to change them.

## Notes for the System Dynamics model

- Export → `variable_summary`: use `favourable_percent` (handles questions where "No" is good).
- Variables are pooled across the questions linked to them. Check `variable_by_group` before pooling
  answers from doctors and patients.
- Yes/No gives proportions. For delays and rates, add **Number** questions by hand. Rating scales give ordinal values: report the distribution as well as the mean.
- Percentages describe your sample, not population prevalence.

## Developing

    cd frontend && npm install && npm run dev      # live-reload UI at http://localhost:5173 (run.py must also be running)
    cd frontend && npm run build                   # rebuild what run.py serves

Vite 8 needs Node 20.19+ or 22.12+.

Backend tests (no key or quota used):

    .venv/bin/python -m pip install -r backend/requirements-dev.txt
    cd backend && ../.venv/bin/python -m pytest -q

On Windows use `..\.venv\Scripts\python.exe`.

## Where things are

    backend/app/main.py          FastAPI entry point
    backend/app/models.py        database tables
    backend/app/routers/         auth, admin and field APIs
    backend/app/services/        PDF, Gemini, analysis, analytics and export
    backend/app/i18n.py          the eight languages and the respondent-screen words in each
    frontend/src/admin|field/    the two portals
    data/                        database and uploaded PDFs


## Understanding research variables and evidence

- **Evidence** is a traceable passage from an uploaded source document. The app stores the document title, PDF page, exact quotation and topic/domain.
- **Research variable** is the measurable idea your study wants to understand (for example, whether a participant had access to a UACR test). It is not itself a survey question.
- **Question** is the plain-language prompt asked to a participant or healthcare worker to collect information about that variable.
- **Domain** is only a broad filing category (for example, UACR awareness or referral practices). A domain is not evidence and does not prove a claim.

Recommended chain: source document → verified evidence passage → research variable → respondent-appropriate question → researcher review → questionnaire publication.

AI-suggested variables now retain the IDs of the evidence passages that support them. Researchers can also edit a variable and link specific evidence passages manually. The advanced variable-based question generator only uses evidence explicitly linked to each selected variable. Existing variables without linked evidence must be linked before they can be used by that generator.

A source citation establishes traceability, not medical validity. Have a qualified clinical/research reviewer check wording, relevance, and whether the source is current before publishing a questionnaire.


## Database: SQLite, PostgreSQL + PostGIS, and migrations

- **On your own computer** nothing needs setting up: the app uses a SQLite file in `data/app.db`.
- **On a server** use PostgreSQL with PostGIS: set `DATABASE_URL=postgresql://user:password@host:5432/dbname`
  (in the environment or `backend/.env`). Docker Compose does this for you.
- **Migrations** (`backend/migrations`, Alembic) run automatically every time the app starts. To run them by hand,
  from the `backend` folder: `alembic upgrade head` (or `python -m app.cli migrate`). After changing
  `backend/app/models.py`, create a migration with `alembic revision --autogenerate -m "what changed"`, check the
  file it writes, and commit it. A test fails if the models and migrations ever differ.
- **PostGIS**: on PostgreSQL the app switches on the PostGIS extension when the server has it and keeps a geography
  point for every interview with a location (with a spatial index), used for distance search. Without PostGIS
  (and on SQLite) the same features work, computed in Python.
- **Back up** a PostgreSQL database with `pg_dump` (Docker: `docker compose exec db pg_dump -U ckd ckd > backup.sql`),
  and the `appdata` volume, which holds uploaded documents.

## Logins (JWT)

Logging in returns a signed JSON Web Token (HS256) that expires after 12 hours. Each token has a unique id kept in
the database, so **Log out**, deactivating a field worker or resetting their password ends that login immediately.
The role (administrator / field worker) is always read from the database, never trusted from the token. The signing
key is `JWT_SECRET` (at least 32 characters; required by the Docker setup); without it, one is made once and kept in
`data/jwt_secret.key`. Server accounts can be managed from the command line:

    python -m app.cli create-admin <username>      (from the backend folder; asks for the password)
    python -m app.cli reset-password <username>
    python -m app.cli list-users

## Deploy on a server with Docker

You need Docker with Compose on the server.

    cp deploy.env.example .env                 # set POSTGRES_PASSWORD and JWT_SECRET
    cp backend/.env.example backend/.env       # add GEMINI_API_KEY (and ODK Central, if used)
    docker compose up -d --build
    docker compose exec app python -m app.cli create-admin admin

Open `http://<server>:8000`. This starts two containers: the app (frontend built inside the image, runs as a
non-root user, health-checked) and PostgreSQL 16 with PostGIS 3.4. Data lives in the `pgdata` and `appdata` volumes,
so rebuilding or updating the app keeps it. Login is always on. **Put HTTPS in front** (for example Caddy, Nginx
or your institute's reverse proxy) before collecting real data. To update: `git pull`, then
`docker compose up -d --build`.

## ODK Collect (offline interviews)

On **Fieldwork & links → ODK Collect** (and on the study's **Publish & collect** step as **ODK form**):

1. **Download XLSForm** for a published questionnaire. It has the same questions in the same language, the answer
   options (with Don't know / Not applicable where allowed), the consent statement (no consent: no questions; the
   refusal is still recorded), the area type and an optional GPS location.
2. Upload it to **ODK Central** (or KoboToolbox) and give field workers ODK Collect on Android. They interview
   offline and send when they have signal. Give each field worker the same username in ODK Collect
   (Settings → User and device identity) as in this app, so their interviews are credited to them.
3. In ODK Central, **Submissions → Download → CSV**, then **Import submissions** here. Every answer is checked with
   the same rules as answers typed into the app; the import report lists anything not imported and why. Importing
   the same file again adds nothing twice.

With `ODK_CENTRAL_URL`, `ODK_CENTRAL_EMAIL`, `ODK_CENTRAL_PASSWORD` and `ODK_CENTRAL_PROJECT_ID` in `backend/.env`
(a Central web user who is Project Manager), **Send form to ODK Central** and **Fetch submissions** do steps 2 and 3
directly. The password stays on the server.

## Interview locations and the map

- In the Field portal, **New respondent** has an optional **Record location (GPS)** button; it can also be added
  later on the survey screen. ODK Collect records it with its own GPS question. Readings weaker than ±100 m are
  flagged so the field worker can try again outdoors.
- **Interview map** (Results) shows every located interview, coloured by area type, with the same filters as Analysis.
  Click the map or an interview, choose a radius and **Find interviews** to list those within that distance,
  nearest first. Map tiles come from OpenStreetMap, so the background needs internet; the points and the search work
  without it.
- Excel/CSV exports add a `locations` sheet; **Locations (GeoJSON)** opens in QGIS or any GIS tool.

## Printable reports (Jinja2)

- **Responses → (a response) → Print record**: the interview on one page (answers in the respondent's language with
  the English meaning, consent, location, observation) for the study file.
- **Analysis & export → Printable report**: totals, who was interviewed, every question's results with confidence
  ranges, and the location summary, with the page's filters applied.

Both open in a new tab; use **Print / Save as PDF**. The templates are in `backend/app/templates`.

## Development

Backend tests (run from `backend`):

    python -m pip install -r requirements-dev.txt
    python -m pytest -q                                           # SQLite
    TEST_DATABASE_URL=postgresql://postgres@localhost:5432/ckd_test python -m pytest -q   # PostgreSQL + PostGIS

`TEST_DATABASE_URL` must point to an **empty test database**: everything in it is deleted first.

Frontend (run from `frontend`; Node.js 20.19+ or 22.12+):

    npm ci
    npm run typecheck      # TypeScript, strict mode
    npm run build          # type check + production build into frontend/dist
    npm run dev            # live-reloading dev server on :5173 (start the backend with python run.py too)

**Git and GitHub.** This folder is already a Git repository (branch `main`) with every file staged, so the first
commit carries your own name. Once, on your computer:

    git config --global user.name "Your Name"
    git config --global user.email "you@example.com"      # the email of your GitHub account

Then, in this folder, create the first commit, make an empty repository on GitHub (no README), and push:

    git commit -m "CKD-UACR app v24"
    git remote add origin https://github.com/<you>/<repository>.git
    git push -u origin main

GitHub Actions (`.github/workflows/ci.yml`) then runs the backend tests on SQLite and on PostgreSQL + PostGIS, the
frontend type check and build, and the Docker build on every push. `.gitignore` keeps `.env` files, the `data/`
folder and signing keys out of Git: never commit them.

## Excel downloads

| What | Where | Contents |
|---|---|---|
| Blank form | Publish → **Download → Form as Excel** (draft or live); study **Publish & collect → Form (Excel)** | One row per question with its answer options and an **Answer** column with a drop-down of the allowed answers (numbers checked), in the questionnaire's language. Fill it in Excel or print it |
| Filled forms | Publish → **Download → Filled forms as Excel**, or **Filled forms** beside any version; study **Publish & collect → Filled forms (Excel)** | The form, plus **Filled forms** (one row per interview, one column per question, answers as words, with who collected it, area, consent, dates, location and observation) and **Answer codes** (the stored values) |
| One filled form | Responses → click a response → **Download (Excel)** | That interview, question by question |
| All responses with statistics | Responses → **All responses (Excel)**, or Analysis & export → **Export Excel** | Every sheet used for analysis (summaries, confidence intervals, comparisons, codebook, locations) |

## What happens behind the scenes

1. **Upload a PDF** → the server stores it once (duplicates are recognised by their SHA-256), reads the text of
   every page (PyMuPDF) and scores each page for the research topic. Scanned pages without text are reported.
2. **Generate questionnaire** → the most relevant pages are sent to Gemini with your topic and language. Every
   suggested question must quote its page; the server checks the quote against that page and keeps or rejects each
   suggestion, with the reason. Kept ones become **draft questions** in a draft questionnaire. Every step (pages,
   prompt, reply, decisions) is recorded on **Processing steps**.
3. **Review** → you approve variables, check source pages and approve or edit questions.
4. **Publish** → a named clinical reviewer approves; the questionnaire is frozen as **version N** (never changed
   afterwards, so answers always match the exact questions asked).
5. **Collect** → field workers (signed in, JWT) or the public link (anonymous code) or ODK Collect (offline, imported)
   create **surveys**: consent first, then answers, checked against the version's answer rules, with optional GPS.
6. **Results** → Responses, Analysis (statistics), Interview map, printable reports and Excel/CSV/GeoJSON exports are
   all computed from the submitted surveys in the database (SQLite on a computer, PostgreSQL + PostGIS on a server).
