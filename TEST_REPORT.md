# Test report — CKD–UACR Research and Field Survey app (v26, updated for v27 to v32)

Tested 20 December 2026, after the v25 to v32 changes. The real flow was not changed for the tests: the app ran as
it is deployed (researcher login on), with a fresh database. Earlier reports follow below.

## Summary

| Check | Result |
|---|---|
| Backend tests, SQLite, with Tesseract OCR installed | **116 passed**, 1 skipped (a PostGIS-only check; SQLite has no PostGIS) |
| Backend tests, SQLite, without Tesseract | **114 passed**, 3 skipped (PostGIS check, and the two OCR-reading tests) |
| Backend tests, PostgreSQL 16 | **106 passed**, 2 not run here: the two PostGIS checks need PostGIS, which would not load on the test machine (v24 gives the same result there). GitHub CI runs them on PostgreSQL + PostGIS |
| Frontend: TypeScript strict · ESLint · production build | clean · clean · builds |
| Browser run-through, login on (Chrome; desktop for the administrator, phone size for the field worker and participant) | **13 of 13 steps pass**, no console, page or server errors |
| Browser check, login off (`CKD_LOGIN_ENABLED=0`) | **3 of 3 pass** |
| Browser check, interview location (GPS) on a phone-size screen | **3 of 3 pass** |
| Browser check, editing on the Publish page (v28) | **4 of 4 pass**: questions listed with answers → Edit → + Add option on a published question → saved as a new question in its place → Approve → Publish v2 → v2 link shown |
| Browser check, v29 clean-up and OCR | **4 of 4 pass**: Dashboard has Upload documents with the OCR tick box (Open field survey gone) → a 3-page scanned PDF uploaded from the Dashboard is read with OCR and ready → one "Processing & history" page with both tabs, OCR step shown, old #history link works → one Preview button |
| Browser check, v30 answers the same everywhere | **4 of 4 pass**: the Publish list shows the same answers as the downloaded PDF (Yes/No/Don't know; options + Don't know + Not applicable; number + both) → Edit shows Yes, No and the extra answers together → ticking Not applicable there shows it in the list and saves it → More → "Edit title, consent and question list" explains where answers are edited |
| Browser check, v31 Dashboard (a month of sample data: 70 responses, 3 field workers, 2 questionnaires) | To do, 6 headline numbers, responses per day with hover and table, breakdowns by channel / area / questionnaire, field worker table and recent activity all correct; no sideways scrolling at 390, 900, 1440 and 2400 px; no bottom bar on any page; no page or console errors |
| Browser check, v32 install on a phone | **4 of 4 pass**: Chrome reports a valid manifest and no installability errors (served as `application/manifest+json`) → the service worker registers and controls the page → with no signal the installed app opens and says it cannot reach the server → on an iPhone, Install app shows the Add to Home Screen steps |
| Screen size and zoom: all 14 pages (13 researcher pages and the Field portal) at 7 widths, 360–1920 px, plus zoom 50%, 100%, 150% and 200% screenshots | **0 problems**: nothing cut off, no sideways scrolling; pages fill the screen when zoomed out |

## Browser run-through, login on

| # | Step | Result |
|---|---|---|
| 1 | Administrator logs in and lands on the Dashboard | Pass |
| 2 | Review questions: the middle "Source page not checked" box is gone; the checklist has 2 steps | Pass |
| 3 | **+ Add option** on a Yes/No question: Yes and No are filled in, a third option is added, saved as multiple choice, then approved | Pass |
| 4 | Publish: the participant link appears under the questionnaire's name | Pass |
| 5 | **Copy**: "Link copied" pops up at the top right and closes by itself after 5 seconds | Pass |
| 6 | The pop-up closes at once with ✕ | Pass |
| 7 | Download menu beside the name: PDF and Word only, no Excel | Pass |
| 8 | Analysis & export: no "Export Excel"; CSV, printable report and GeoJSON are there | Pass |
| 9 | Administrator opens the Field portal: **← Admin** is shown and opens the Dashboard | Pass |
| 10 | Field worker signs in on a phone: no **← Admin**, and the logo is not a link | Pass |
| 11 | Field worker interview: consent, picks the added option ("Private laboratory"), submits | Pass |
| 12 | Participant opens the link shown on the Publish page, agrees, answers, submits | Pass |
| 13 | Responses: both interviews saved, with "Private laboratory" as the answer | Pass |

## Browser check, login off

| # | Step | Result |
|---|---|---|
| 1 | The main address opens the Dashboard | Pass |
| 2 | Field portal: no **← Admin** and the logo is not a link (no administrator is signed in) | Pass |
| 3 | Researcher pages still open from their address | Pass |

## Browser check, interview location (GPS)

| # | Situation | Result |
|---|---|---|
| 1 | Secure address, location allowed (Guntur, ± 12 m) | Recorded, shown as 16.30670, 80.43650 ± 12 m, and saved with the interview: Pass |
| 2 | Location blocked for the site | Clear message on how to allow it; the interview still starts: Pass |
| 3 | `http://` Wi-Fi address (as from `run.py --lan`) | Explains that GPS needs an `https://` address (v26 said "permission was refused"): Pass |

## Backend tests added or changed

- **New (v31): `test_v31_dashboard.py`.** Two field interviews, one in progress, one refusal and one participant-link
  response change every Dashboard number as expected: totals, last 7 days, in progress, consent, channels, area
  types, questionnaire, the field worker's row, and the newest-first activity list.
- **New (v29): `test_v29_ocr.py` (5 tests).** The app info says whether OCR is installed. A scanned PDF is read with
  OCR while uploading, well enough for the word-for-word quote check, and the step is recorded. With OCR off it is
  marked "needs OCR" and **Read scanned pages with OCR** fixes it later. Without Tesseract, uploads work as before.
  A normal PDF is never sent to OCR. `test_processing_steps` expects the OCR step for its nearly empty page when
  Tesseract is installed.
- **New (v28), in `test_v25_v26_changes.py`:** editing from the Publish page changes a draft question in place; a
  published question with new options is replaced by a new question in that questionnaire (the old one and its
  answers stay as they were) and version 2 carries the options; wording-only edits stay in place; a question from
  another questionnaire cannot be edited there.
- **New (v27): `test_v22_location_odk_reports.py::test_rough_laptop_location_is_kept`.** A city-level reading
  (± 150 km) is saved instead of refused.

- **New: `test_v25_v26_changes.py` (10 tests).** A new question is Yes/No. Adding options makes it multiple choice,
  which needs approval again, and it can go back to Yes/No. Option limits are 2 to 12. Yes and No exist in all eight
  languages. Added options reach the participant and the answer is labelled correctly. Publishing makes a link that
  is still shown after a reload. A new version gets its own link. A link made before v26 is hidden and can be
  replaced. A disabled link shows nothing. A draft has no link.
- **New: `test_studies.py::test_answers_are_yes_no_even_if_mixed_is_asked`.** The Studio generator gives Yes/No
  only, even when asked for "mixed" answers.
- **Changed to the new flow, still covering the same features:**
  - `test_review_fixes`, `test_languages`, `test_large_and_repeat`, `test_history`: the pretend AI returns Yes/No
    questions, and the tests add the multiple-choice options by hand, as a researcher would.
  - `test_topic`: number and multiple-choice suggestions are now rejected.
  - `test_final_checks`: publishing makes a link, and a new link replaces it.
  - `test_v22_jwt_and_migrations`: the database is at migration `0003_share_link`.

---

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
