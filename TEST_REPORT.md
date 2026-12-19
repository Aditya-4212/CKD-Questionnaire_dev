# Test report — CKD–UACR Research and Field Survey app (v24)

Tested 19 December 2026 (a full review of version 23). Earlier reports follow below.

| Check | Result |
|---|---|
| Backend tests, SQLite | **95 passed**, 1 skipped (PostGIS-only) |
| Backend tests, PostgreSQL 16 + PostGIS 3.4 | **96 passed** |
| TypeScript strict · ESLint (rules of hooks) · production build | clean · clean · builds |
| Access sweep: all 110 endpoint/method pairs with no login, a field worker and an administrator (login on) | All correct |
| Forged `X-Forwarded-For: 127.0.0.1` from outside, server started as the Docker image starts it | Before: administrator created. After: refused; setup from the server itself still works |
| Chrome: researcher opens Field portal → worker A signs in → researcher logs out → worker B signs in → starts an interview | Before: credited to worker A. After: credited to worker B; nothing left on the device |
| Chrome (phone size): worker's login ended mid-interview by a password reset | Sign-in screen → signs in → reopens → "Recovered 2 answers" → saved on the server; backup removed after saving and on log out |
| Chrome: public link with login on, no one signed in | Participant consents, answers, sends; saved as "Public link" |
| Chrome: field worker added on 127.0.0.1 | Sign-in card warns the address works only on this computer |
| Version 23 browser test (login on) and version 22 browser test (login off) on version 24 | Both pass, no page, console or server errors |

New tests (`test_v24_review_fixes.py`, 5): forged `X-Forwarded-For`, `Forwarded` and `X-Real-IP` cannot create the
first administrator; the phone address is offered only when known; the Docker command does not trust forwarded
addresses.

---

# Test report — CKD–UACR Research and Field Survey app (v23)

Tested 19 December 2026. Earlier reports follow below.

| Check | Result |
|---|---|
| Backend tests on SQLite | **90 passed**, 1 skipped (PostGIS-only check) |
| Backend tests on PostgreSQL 16 + PostGIS 3.4 | **91 passed** |
| Frontend: TypeScript strict, ESLint (rules of hooks), production build | 0 errors, 0 warnings, builds |
| Browser test, login on (Chrome, fresh database) | First-run administrator → every page opens → field worker added with a generated password (details shown once) → password reset with Generate → researcher opening the Field portal is asked for a field worker sign-in → **Hand this device to ravi** → ravi signs in (username filled in), cannot open researcher pages, records GPS and submits a Telugu interview → logs out → researcher signs in again → a PDF upload on a slowed network is shown in the bottom bar **on another page** and again on Documents when coming back, then Ready → a generation started on Documents is reported on Responses and its result is still shown back on Documents → Excel: blank form, filled forms (ravi's interview in the row), one filled form, all responses → **Change my password** and sign in with the new one. No page or console errors; no server errors |
| Browser test of version 22, login off (`CKD_LOGIN_ENABLED=0`) | Passes unchanged |

New backend tests (9, `test_v23_auth_excel_progress.py`): login required by default; first administrator only once;
change own password (wrong current, same, too short, other devices signed out, this one kept); field worker needs
a password, can work, never reaches admin pages, can change their own password; documents report a generation in
progress and the dashboard counts it; a restart marks unfinished generations "Interrupted"; blank Excel form
(questions, options, drop-down lists, number check, formula-looking text kept as text, draft); filled forms and one
filled form as Excel (answers as words and codes, location, observation; login needed); filled forms with none yet.

Changed tests (because login is now on by default): `test_large_and_repeat.py` sets its login mode explicitly;
`test_no_login.py::test_env_cannot_turn_login_back_on` now checks that, with login switched off, an old
`LOGIN_REQUIRED=1` still cannot switch it on; the version 22 default-login test checks the new default.

---

# Test report — CKD–UACR Research and Field Survey app (v22)

Tested 19 December 2026. The report for earlier versions follows below.

## What was tested, and how

| Check | Result |
|---|---|
| Backend tests on **SQLite** (`python -m pytest -q`) | **81 passed**, 1 skipped (the PostGIS-only check) |
| Backend tests on **PostgreSQL 16 + PostGIS 3.4** (`TEST_DATABASE_URL=… python -m pytest -q`) | **82 passed** |
| The 55 tests of version 21 | All pass on both databases; their code is unchanged |
| Frontend **TypeScript, strict mode** (`npm run typecheck`) | 0 errors |
| Frontend production build (`npm run build`) | Builds; the map loads separately so field workers' phones do not download it |
| **Upgrade of a real version 21 database** (made by version 21's own code, with data) | Recognised, upgraded to the latest migration, data kept |
| **Server setup as in Docker** (from `backend`, PostgreSQL + PostGIS, `JWT_SECRET`, `CKD_LOGIN_ENABLED=1`) | CLI creates the administrator; admin pages refused without login (401) and open with the JWT (200); health check passes; spatial queries use PostGIS |
| `docker compose config` | Valid. The image itself could not be built in the test environment (no access to Docker Hub); GitHub Actions builds it on every push |
| **Browser test in Chrome** (desktop 1366 px and phone 390 px), fresh database | Every sidebar page opens with no page or console errors; a field worker signs in on a phone, records GPS, answers a Telugu questionnaire (yes/no, number, multiple choice) and submits; the admin sees the response with its location, opens **Print record**, sees the interview on the **map** and finds it with the distance search, downloads the **XLSForm**, opens the **Printable report**; the study flow's new-study screen still opens |

## New tests (27)

- **JWT** (`test_v22_jwt_and_migrations.py`): token contents and lifetime; tokens signed with another key, changed
  payloads, the "none" algorithm, expired tokens, version 21 tokens and never-issued sessions are refused; log out,
  password reset and deactivation end logins immediately; roles come from the database; weak `JWT_SECRET` refused;
  the old `LOGIN_REQUIRED` setting cannot switch login on.
- **Migrations**: database at the latest revision and identical to the models; PostGIS column and spatial index on
  PostgreSQL; version 21 and older databases upgraded without data loss; migrations reverse and re-apply;
  every PostgreSQL address spelling uses the right driver; the command-line tool.
- **Location and map** (`test_v22_location_odk_reports.py`): GPS saved on start or later, optional, range-checked
  (including the 0,0 "no fix" reading); public link location; GeoJSON (longitude first), area summary, distance search
  (Guntur → Tenali 23 km → Vijayawada 32 km, identical with PostGIS and in Python), filters, `locations` sheet and GeoJSON export.
- **ODK**: the XLSForm converts with pyxform (the converter ODK uses), in the questionnaire's language, with text
  that looks like a spreadsheet formula kept as text; CSV import of valid, refused, invalid, wrong-version,
  unanswered, rejected-in-Central and ID-less submissions with the right report; importing twice adds nothing;
  JSON import; ODK Central send and fetch against a stand-in Central server, including a wrong password.
- **Reports**: interview record and summary report render, show Telugu text, and escape HTML typed by users.

## Bug found by the TypeScript conversion

The **Available questions** list when editing a questionnaire's questions (Publish) used `<Badge>` without importing
it. In version 21 that list failed with an error whenever it had questions to show. Fixed.

---

# Final test report — CKD–UACR Research and Field Survey app (v12)

Tested 15 December 2026.

## How it was tested

1. **Clean install** from the zip in a fresh Python virtual environment, following the README (Python 3.13; code
   checked compatible with Python 3.10+). Frontend rebuilt from scratch with `npm ci` (Node 22): builds, 0 vulnerabilities.
2. **Automated tests**: 14 backend tests (`backend/tests/`), all passing, together and file by file. They cover login
   on and off, review fixes, topic filter, publish anyway, and the final checks below.
3. **Browser walkthrough** of every page and feature through the real interface (Chromium), at desktop width (1366 px)
   and phone width (390–420 px), watching for console errors, failed requests and page overflow. A sample 3-page
   CKD/UACR guideline PDF was used. Gemini was replaced by a stand-in returning realistic answers, so no key or quota
   was used; everything else (quote verification against the PDF, database, API, screens) ran for real.

## Results

| Area | What was checked | Result |
|---|---|---|
| Dashboard | Counts, Test Gemini, Upload / Field portal buttons | Pass |
| Documents | Upload, duplicate upload refused, edit source details, generate patient questionnaire (5 created, 2 bad AI suggestions rejected: wrong quote, off-topic), extract evidence, show evidence, open PDF page, superseded edition cannot generate, cited document cannot be deleted | Pass |
| Evidence | List, filters, Check page with printed page number | Pass |
| Variables | Approve, edit, suggest from evidence (AI) | Pass |
| Review questions | Approve question + variable, edit wording (returns to draft), rewrite with AI, write a question (variable required), reject, check pages, bulk approve, "Approve without reviewing?" warning, advanced generator (rejects citations not linked to the variable; success path tested) | Pass |
| Publish | Preview, normal publish with approver and note, Publish anyway warning and "not fully reviewed" mark, rejected questions and superseded sources always block, published question type/options locked | Pass |
| Fieldwork | Public link with expiry and response limit, copy/open, disable link, add / rename / deactivate field worker, assign version | Pass |
| Field portal (phone) | Choose worker, register with area type and consent, all four answer types (yes/no, number, multiple choice, rating), save for later, submit, consent refusal | Pass |
| Public link (phone) | Logo and consent shown, submit blocked until consent, submit, decline, closes at response limit, invalid or disabled links show "Form unavailable" | Pass |
| Responses | List, search, survey detail, erase respondent on consent withdrawal | Pass |
| Analysis & export | Charts and tables; figures checked by hand against the submitted answers (e.g. 33.3% favourable, mean rating 2.67, choice split 1 / 2); Excel (12 sheets) and CSV zip (11 files) download with readable answer labels | Pass |
| Look | Logo in top bar, tab icon and public form; blue theme; navigation only in the left sidebar | Pass |

## Problems found and fixed in v12

1. First page load on a brand-new database could show an error (HTTP 500) — fixed.
2. "Publish" sidebar badge counted questionnaires already published — fixed.
3. Dashboard counted full or expired public links as active — fixed; link table now shows the state.
4. "Write a question" defaulted to the Doctor group — now CKD patient.
5. Extract evidence reported "0 saved" without saying the passages already existed — fixed.
6. README described the old top-bar switch and "Where you are" card — updated.

## Not tested here (needs your setup)

- **A real Gemini call.** Add your key to `backend/.env` and press **Test Gemini** on the Dashboard, then generate from
  one real guideline and read the questions it produces.
- **Real phones over Wi-Fi** (`python run.py --lan`) and Windows specifically (tested on Linux; the code has nothing
  Windows-specific, and the README gives the Windows commands).
- **Scanned PDFs** need OCR first; the app reports this rather than generating.

## Before real data collection

- Login is off. Anyone who can open the address can use the app, so use it only on your own computer, or set
  `LOGIN_ENABLED = True` in `backend/app/config.py` before sharing it on a network.
- `--lan` is plain HTTP. For real fieldwork, host it with HTTPS (ask your institute).
- Use your ethics-approved consent wording, and back up the `data/` folder regularly.
