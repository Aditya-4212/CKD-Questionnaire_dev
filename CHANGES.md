# Changes

## 20 December 2026 (v32): install the app on a phone

- **The app can be installed on a phone's home screen** and opens full screen, like an app, with its own icon
  (the institute logo) and name "Questionnaires". It needs the `https://` address (for example the Railway one).
  - **Android (Chrome):** tap **Install app** (in the top bar, or under the sign-in box), or Chrome's menu → **Install
    app** / **Add to Home screen**. A long press on the icon offers shortcuts to **Field survey** and **Dashboard**.
  - **iPhone / iPad (Safari):** tap **Install app** for the two steps: Share → **Add to Home Screen**.
  - The button disappears once the app is opened from the home screen.
- Added: `manifest.webmanifest`, home-screen icons (normal, Android maskable, Apple), and a small service worker
  (`sw.js`). Pages always come from the server, so a new version shows at once; built files are kept on the phone
  to open faster. Nothing from the API (answers, logins) is stored by it. With no signal the installed app still
  opens and says it cannot reach the server.
- Updating the app online updates the installed app too: nothing to reinstall.

## 20 December 2026 (v31): a real Dashboard, and no bottom bar

- **The Dashboard is a survey-operations overview**, as used for field surveys:
  - **To do**: what waits for you (documents being read, source pages to check, variables to approve, questions
    to review, questionnaires with changes to publish, interviews in progress), each a link to its page.
  - **Headline numbers**: responses submitted (and in the last 7 days), submitted today, interviews in progress,
    consent rate (and how many declined), field workers active in the last 7 days, live questionnaires (and
    active participant links).
  - **Responses per day** for the last 30 days, with the number for each day on hover and a table view.
  - **Responses by channel** (field workers, participant link, ODK), **by area type** and **by questionnaire**.
  - **Field workers**: last 7 days, submitted, in progress, declined and last submission for each one.
  - **Recent activity**: the latest responses, published versions and uploaded documents.
  - The Gemini API key check stays at the bottom.
- **Upload documents is no longer on the Dashboard**: upload on the Documents page as usual (with the OCR tick box).
- **The dark bar at the bottom of every page is gone.** Uploads and generations still show on the Documents page,
  and the number beside Documents in the sidebar says how many are being worked on.

## 20 December 2026 (v30): every screen shows the same answers as the printed form

- **"Don't know" and "Not applicable" are shown wherever a question's answers are shown.** The Publish page's
  question list showed only Yes / No (or the options), while the downloaded form also printed Don't know and Not
  applicable. The list now shows them too (dashed), as Review questions and the form already did.
- **The question editor shows them with the options.** Under the Yes / No (or your options) come **Extra answers**:
  Don't know and Not applicable, each marked "shown" or "not shown", in the question's language. They used to be two
  tick boxes at the bottom of the editor ("Allow Don't know"), easy to miss. Same settings, same saving.
- **More → "Edit title, consent and question list"** (it said "Edit questions and consent") says what it changes, and
  the form it opens points to **Edit** beside each question for wording and answers.

## 20 December 2026 (v29): OCR for scanned PDFs, and repeated features removed

- **Scanned PDFs are read with OCR while uploading.** Pages with little or no selectable text (scans, photos of
  pages) are read with Tesseract in English, Telugu, Hindi, Kannada, Odia, Tamil, Bengali and Nepali, as one more step
  of the normal upload (shown on Processing steps). Nothing else about uploading changes. A **Read scanned pages
  (OCR)** tick box beside **Upload documents** (Dashboard) and **Choose PDFs** (Documents) switches it off; the
  browser remembers the choice. Documents and Studies both use it.
- **Read scanned pages with OCR** in a document's **More** menu reads a scan that was uploaded before, or with OCR
  off, without uploading it again.
- The Docker image installs Tesseract, so OCR works on Railway. Without Tesseract (e.g. `python run.py` on a computer
  where it is not installed) uploads work as before, and the tick box says OCR is not installed.
- OCR of English pages is accurate; OCR of Indian-language scans is less accurate. Quotes are still checked word
  for word against the page text, so a badly read line cannot become "evidence".
- **One page for the AI's work:** "Generation history" is now a tab of **Processing & history** (with "Processing
  steps"). Nothing in either was removed; old `#history` links open the tab.
- **One Preview button** per questionnaire on the Publish page: it shows the live version, or the draft when it has
  changes not yet published. ("Preview v1" in the green box is gone.)
- **Dashboard:** "Open field survey" is removed (the sidebar's Field survey portal does the same).
- GitHub CI installs Tesseract so the OCR tests run there too.

## 20 December 2026 (v28): edit questions and their answer options on the Publish page

- **Questions (n): answers and editing** under each questionnaire on the Publish page lists its questions in order,
  with their answers (Yes / No, or the options). Each has **Edit**, which opens the same editor as Review questions
  (**+ Add option**, wording, language…), and **Approve** when it needs approval after an edit.
- **Editing a question that is already published** keeps the published one as it is, because collected answers
  refer to its options. Changing its answer options saves a new question in its place in this questionnaire (the
  page says so); approve it and publish the next version. Changing only the wording edits it in place.
- If the question's variable still needs approval, the editor offers **Approve variable** first.

## 20 December 2026 (v27): GPS location works (or says why not), and the app fits any screen or zoom level

- **The app uses the whole screen at every size and zoom level.** The researcher screens were held to a 1280-pixel
  column in the middle, so on a wide screen or when zoomed out there were empty bands on both sides. They now fill
  the width, with the sidebar at the left edge (the bottom progress bar lines up with it too). When zoomed in or on a
  narrow screen, the filter boxes on Review questions wrap onto more rows instead of being squeezed, and the sidebar
  becomes the ☰ menu as before. Checked on every page at widths from 360 to 2880 pixels (zoom 50% to 400%): nothing
  is cut off and nothing scrolls sideways.
- **On an `http://` address the GPS button now says why it cannot work.** Phones share their location only with
  secure `https://` pages (or localhost on the same device). On the Wi-Fi address from `python run.py --lan`
  (`http://192.168…`) the phone refused without asking, and the app wrongly said "Location permission was refused".
  It now explains that an `https://` address is needed (the online address works) and that the interview can go on
  without location. `run.py --lan` and the README say so too.
- **A slow GPS fix no longer ends in an error.** If a precise reading does not come within 20 seconds (indoors, weak
  signal, a laptop without GPS), the app takes a quicker, rougher reading instead, and shows its accuracy (with "weak
  signal: try again outdoors" when it is over 100 m).
- **Rough readings are saved, not refused.** A laptop can report a city-level reading (more than 100 km); saving the
  interview failed with an error. Such readings are now kept, with their accuracy.
- **Location blocked for the site:** the message now says where to allow it (lock or ⓘ icon → Permissions →
  Location) and to check that the phone's Location is on.

## 20 December 2026 (v26): participant link under the name, messages that close, "← Admin" for administrators

- **"← Admin" in the Field portal, for administrators only.** While an administrator is signed in, the Field
  worker app shows **← Admin** (it said "← Studies"), which opens the Dashboard. Field workers never see it, and in
  the Field portal the logo is no longer a link. With researcher login switched off no administrator is signed in, so
  the button is not shown there either (the researcher pages still open from their address). In the researcher
  screens the logo opens the Dashboard.
- **Messages pop up and close by themselves.** The green or red message after an action (saved, copied, an error…)
  now appears at the top right, under the top bar, instead of in the page. It closes after 5 seconds (errors after
  12), or straight away with ✕. Messages that describe a page (such as "Recovered N answers") stay where they were.
- **The participant link is shown under the questionnaire's name.** Publishing now makes the link at once (no
  expiry) and the Publish page shows it under the title with **Copy**, for the live version. Making a new link on
  Fieldwork & links replaces it there too, and the old one stops working, as before. Links are now kept, not only
  their fingerprint, so they can be shown again (database migration 0003 adds `share_path`; it runs by itself at
  start-up). A link made before this version cannot be shown: the page says so and offers **Make a link**.
- **Excel downloads removed** from Analysis & export (Export Excel; CSV, the printable report and GeoJSON stay)
  and from the questionnaire's Download menu (PDF and Word stay). The ODK XLSForm on Fieldwork & links is unchanged.

## 20 December 2026 (v25): Yes/No questions with your own options, tidier question cards

- **Question cards are less cluttered.** The middle box of the review checklist ("Source page not checked: use
  Check page above") is gone. Checking the source page works as before, with **Check page** under the quote and the
  "page not checked" label on the quote; the checklist now has two steps: approve the variable, approve the question.
- **The AI writes Yes/No questions only.** Both generators (from a document on the Documents page, and in the
  Studio) now ask for Yes/No questions and set aside any suggestion that needs another kind of answer, with the
  reason shown in the generation history. The Studio's "Mixed answers" choice is removed.
- **Add your own answer options to any Yes/No question.** Each Yes/No question card has **+ Add option**, which
  opens the edit form with the options listed as Yes and No (in the question's language). Add, change or remove
  options there (2 to 12); with more than Yes and No the question is saved as multiple choice (one answer), and
  **Back to just Yes / No** undoes it. Field workers' phones and the public link show the options as before.
  Number and rating-scale questions can still be written by hand.
- **Dockerfile:** the `VOLUME` line is removed so the image builds on Railway (attach a volume at `/data` there).
  `docker compose` is unchanged: it mounts its own volume at `/data`.

## 19 December 2026 (v24): fixes from a full review of version 23

Every automated check passed on version 23, so this review went further: a sweep of all 110 API endpoints with no
login, a field worker's login and an administrator's login; a line-by-line reading of the new code; and real-browser
tests of the situations that happen in the field. Found and fixed:

1. **Interviews could be credited to the wrong field worker (serious).** If a researcher opened the Field portal and
   a field worker signed in there, that sign-in stayed on the device after the researcher logged out. When another
   field worker then signed in, the screen greeted them by name but their interviews were saved under the first
   worker. Reproduced in Chrome, fixed (any sign-in or sign-out now ends a field sign-in left on the device), and
   checked in Chrome again: the interview is credited to the right person.
2. **Security (Docker only, before the first administrator exists).** The Docker image trusted forwarded addresses
   from anyone, so a request with a forged `X-Forwarded-For: 127.0.0.1` header could create the first administrator
   from outside. Reproduced against a server started exactly as the image starts it. Fixed twice over: the image no
   longer trusts forwarded addresses, and first-run setup refuses any request that came through a proxy.
   (On a server the first administrator is made with `python -m app.cli create-admin`, as before.)
3. **Unsaved answers were lost when a login ended mid-interview** (12-hour expiry, or the password reset by an
   administrator). Answers not yet saved are now also kept on the phone; after signing in again, reopening the
   interview brings them back ("Recovered N answers") until saved. They are removed once saved and on log out or
   hand-over, so nothing is left on a shared phone.
4. **The sign-in details gave phones an address that only works on the server computer** (127.0.0.1). With
   `python run.py --lan` the details now show the phone address; on a server set `CKD_FIELD_URL`. Otherwise the card
   says the address works only on this computer.
5. **Logging out or handing a device over while a PDF was uploading stopped it silently**, and the next person
   could see the previous person's upload list. Now it asks first, closing the tab mid-upload asks too, and nothing
   carries over to the next person.

Also checked and fine: every endpoint's access rules (no login → 401, field worker on researcher pages → 403,
researcher on field-worker actions → 403); the public link with login on; the shipped `frontend/dist` matches the
source exactly; both earlier browser tests pass unchanged.

## 19 December 2026 (v23): login on, Documents keeps its progress, Excel forms

- **Documents keeps showing work in progress when you switch pages.** Uploads and questionnaire generations used to
  live only inside the Documents page, so opening another page hid them (the work went on, unseen). They now run in
  an app-wide store: a bar at the bottom of every page shows "Uploading … %" or "Generating a questionnaire from …",
  with **Open Documents**; coming back shows the same upload steps and the generation result. The server also reports
  a generation in progress for each document, so it shows after a full reload too, and the sidebar shows how many
  documents are being worked on. A generation cut off by a restart is marked "Interrupted", not "running" for ever.
- **Excel forms.** The blank form as Excel (drop-down of allowed answers per question, number checks, in the
  questionnaire's language), **filled forms as Excel** (one row per interview, one column per question, plus the stored
  codes), **one filled form** as Excel from Responses, and **All responses (Excel)** on Responses. On Publish (draft,
  live and earlier versions) and on the study's Publish & collect step.
- **Login is on by default and works end to end:** first-run administrator, everyone signs in on one screen,
  **Change my password** (other devices signed out), sessions end on log out, password reset or deactivation.
  `CKD_LOGIN_ENABLED=0` switches researcher login off on one computer for demonstrations.
- **Field workers: Generate password.** Readable passwords such as `mango-river-4827`, or your own (one shared
  password is allowed). The sign-in details are shown once with **Copy details**. **Reset password** now works in
  every mode (it was hidden while login was off) and has Generate too.
- **Fixed:** with researcher login off, the Fieldwork page hid the password box although field workers must sign in,
  so adding a field worker there failed with "Enter a password". It is always shown now.
- **Fixed:** with login on, a researcher opening the Field portal got "Field worker access only" errors. It now asks
  a field worker to sign in, while the researcher stays signed in.
- **Hand this device to a field worker:** signs the researcher out on that device only, opens the sign-in with the
  field worker's username filled in; the field worker logs out to give it back.
- **Frontend lint:** ESLint with React's rules of hooks (`npm run lint`, also in CI). It confirmed no component calls
  hooks after an early return (one such mistake in a new screen was caught by the browser test and fixed before release).
- Tests: 82 → 91 backend tests; new browser test of the whole login-on flow; the version 22 browser test still passes
  with login off.

## 19 December 2026 (v22): professional tech stack, same flow

Everything in version 21 works as before (all 55 earlier tests still pass unchanged). Added around it:

- **PostgreSQL + PostGIS** on a server (`DATABASE_URL`), SQLite kept for your own computer. The code is the same for
  both; the full test suite runs on both.
- **Alembic migrations** replace the hand-written column additions. They run at startup; a version 21 database is
  recognised and upgraded in place without losing data (tested with a real version 21 database). A test checks that
  the models and migrations never differ; migrations can be reversed.
- **JWT logins**: signed tokens (HS256, 12 hours) with a unique id kept in the database, so Log out, deactivating a
  field worker or resetting their password ends the login at once. Roles always come from the database. Weak
  `JWT_SECRET` values are refused. Login switches on with `CKD_LOGIN_ENABLED=1` (Docker always does).
- **Command line** for servers: `python -m app.cli create-admin | reset-password | list-users | migrate`.
- **Interview location (GPS)**: optional **Record location** in the Field portal (when starting, or later on the
  survey screen), shown on Responses, in a `locations` export sheet and as **GeoJSON**. The public link API accepts a
  location too (no button on the public form, which stays anonymous).
- **Interview map** (Results): Leaflet + OpenStreetMap, coloured by area type, filters, and "interviews within X km"
  (PostGIS in the database when available, otherwise computed in Python).
- **ODK Collect**: each published questionnaire downloads as an **XLSForm** (same questions, language, options,
  consent, area type, GPS), validated with pyxform, the converter ODK uses. **Import submissions** from ODK Central's
  CSV (or JSON); answers are checked like answers typed into the app; duplicates are never imported twice; refusals
  are recorded. Optional direct **Send form to ODK Central** / **Fetch submissions**.
- **Printable reports (Jinja2)**: **Print record** for one interview, **Printable report** on Analysis.
- **TypeScript**: the whole frontend is TypeScript in strict mode (`npm run typecheck`). It found a real bug from
  version 21: the **Available questions** list when editing a questionnaire's questions (Publish) used the `Badge`
  component without importing it, so that list failed whenever it had questions to show. Fixed.
- **Docker**: `Dockerfile` (frontend built inside, non-root, health check) and `docker-compose.yml` (app + PostGIS).
- **Git + GitHub**: the folder is a Git repository; GitHub Actions runs every test on SQLite and PostgreSQL + PostGIS,
  the type check, the build and the Docker build on each push.
- Tests: 55 → 82 backend tests (27 new), plus an end-to-end browser test of every page and the GPS interview flow.

## 17 December 2026 (v21): clearer Dashboard, Documents, Publish and Analysis

- **Sidebar:** Dashboard first (the app opens there), then Research studies.
- **Dashboard:** only what is needed: what the app does, **Upload documents**, **Open field survey** and **Test API key**.
  The counts are gone from here for now. Files chosen with Upload documents go straight to **Documents**, where the
  upload and its steps show.
- **Documents:** a short list, one row per document with its language and **Generate questionnaire**; everything else
  (extract evidence, show evidence, edit source details, open/download PDF, generated questions, processing steps,
  clear evidence, delete) is under **More**. Each new upload shows its steps: Uploaded → Text read (pages) → Pages
  about the topic → Ready, with Generate questionnaire and See every step. Folder import is one click away.
- **Publish:** each questionnaire shows its status (Draft / Live vN / Live with changes not published), language,
  questions, responses, active links and field workers. **Download** gives the form as **PDF or Word**, for the current
  draft and for the live version (earlier versions too). **More**: edit questions and consent, review its questions,
  open its study, duplicate, delete a never-published draft. One **Publish** dialog: clinical reviewer, optional note
  and the confirmation tick. Filter by All / Drafts / Live / Changes to publish. The Word form is also on the study's
  Publish & collect step.
- **Analysis:** filters for questionnaire, respondent group, area type, collected by (link, field workers or one
  worker) and dates, applied to every tab and to exports. Tabs:
  - Overview: who answered, and favourable answers by variable with 95% confidence ranges (Wilson).
  - Questions: counts and confidence ranges per question; choice and number questions.
  - Compare groups (by area, group, language, link vs field worker, or field worker): % Yes per group with confidence
    ranges and a chi-square test (Fisher's exact for small 2×2 tables), effect size (Cramér's V); choice questions by
    chi-square; numbers and ratings by Mann-Whitney U / Kruskal-Wallis; p-values adjusted for many tests
    (Benjamini-Hochberg q). Small-count warnings are shown.
  - Relationships: cross-tabulate any two questions (e.g. heard of the test × had the test) with row percentages,
    the test and a plain-English summary.
  - Tables & export. Excel now also has `compare_by_setting` / `compare_by_respondent_group` sheets and confidence
    interval columns.
- New dependency: `scipy` (run the pip install command again).
- Tests: `tests/test_stats_analysis.py` (every statistic checked against hand-worked values and an independent scipy
  calculation, filters, edge cases, Excel) and `tests/test_ui_publish_forms.py` (PDF/Word forms, duplicate, delete).

## 17 December 2026 (v20): Studies inside the main app

- Research studies are no longer a separate screen. **Studies** is the first item in the left sidebar and the page the
  app opens on; the study list, a new study and each study's five steps all open in the main content area, with the
  same blue top bar and sidebar as every other page (also on phones, through the ☰ menu).
- The separate top bar, the "Advanced" link and the "← Studies" button are gone. Sidebar group names lost their
  numbers (Sources, Review, Publish, Collect, Results) so they do not clash with a study's five steps.
- Addresses: `#studies` (list), `#new` (new study), `#study/12/review` (one study at one step); `#field` is still the
  field worker app.

## 17 December 2026 (v19): any research topic, five simple steps

- **New main screens.** The app opens on "Create research questionnaires in minutes." and works in five steps per
  study: Topic → Documents (optional) → Generate → Review → Publish & collect. Plain words, little text, advanced
  options folded away. All earlier pages still work under **Advanced** (top right).
- **Any topic, understood first.** You type a research area, an optional focus, who will answer and optional context.
  Gemini explains it back: a short summary, how the area and focus connect (e.g. how UACR testing relates to CKD),
  key ideas, what questions could measure grouped into themes, and search words used to find relevant pages. The
  CKD/UACR wording built into the old generator is not used for new studies.
- **Extraction you can see.** Each uploaded document shows its extracted text page by page, the pages that mention
  the topic (with the sentence and words that matched), and the key information Gemini found: summary, key findings
  (each with page and a quote checked word for word on the page), important concepts, things to measure and the most
  relevant sections. Pages without readable text and scanned files are reported clearly, and the Generate step lists
  any problem before you generate. Word (.docx) and text files can be uploaded as well as PDFs.
- **Better generation.** One request uses the topic understanding, each document's findings and its most relevant
  pages. Questions: on topic, simple everyday words, one idea each, read-aloud friendly, ordered from general to
  specific, Yes/No by default ("Mixed" answers under More options). The app removes repeats and near-repeats, checks
  the language, and attaches a source only when its quote is really on the cited page. Every suggestion, kept or not,
  is kept in Generation history and every step in Processing steps.
- **Review without approvals.** Edit, add, delete, reorder, "Rewrite with AI" (a suggestion you accept or discard),
  edit the title and consent statement, preview as a participant. Source check is optional.
- **One clinical review.** Publishing needs only a reviewer's name and a tick: "I have checked these questions for
  clinical accuracy and participant safety." No separate variable, page-check or question approvals in this flow.
  Publishing makes a participant link straight away; publishing changes later makes version 2 and moves field workers
  and the link to it. Changing the answer type of a question that already has answers creates a new question, so old
  answers keep their meaning.
- **Field workers sign in with a password** (even while the researcher screens are open on your computer). They can
  now open a submitted interview to look back at it. Add field workers and give them access on Publish & collect.
- **Responses** for the study on the same step: counts, list, Excel download, link to charts.
- **Gemini quota.** Requests are spaced to stay under the per-minute limit (`GEMINI_REQUESTS_PER_MINUTE`, default 5;
  0 turns it off). When the daily limit is used up the app stops and says when it resets, instead of retrying three
  times. Documents are read one at a time in the background.
- **Your existing work** (documents and the latest patient questionnaire) appears as the first study, "CKD and UACR".
  Its documents are read for the study only when you press "Read again", so no requests are spent on start-up.
- Database: new `studies` and `study_documents` tables and `questionnaires.study_id`, added automatically.
  New dependency: `python-docx` (run the pip install command again).
- Tests: `tests/test_studies.py` runs the whole flow on a non-CKD topic (hypertension), including Word and text files,
  an unreadable page, repeats, a published-question change, password login and export.

## 17 December 2026 (v18): every generated question is kept

- **New page: 2 · Review → Generation history.** Every question Gemini suggests is stored, every time you generate
  from a PDF: the ones the app kept and the ones its checks rejected. Nothing is lost, including suggestions beyond the
  limit of 15 per generation (before, those were dropped without a trace). Pick a PDF to see its generations
  (Generation 1, 2, 3…, newest first), each with all its suggestions:
  - what the checks decided (kept / kept, same as before / rejected) and the reason (quote not found on page 4, not
    written in Telugu, duplicate of Q0012, over the limit of 15…);
  - your review decision when it was saved (Q0012 · draft / approved / rejected by you);
  - the English meaning, answer options, page, domain and the source quote (click "source quote").
  Filter by "Rejected and not used yet", "Rejected by you in review", language, or search the words.
- **Use this question** brings back any rejected suggestion as a draft question, added to its generation's
  questionnaire when the language matches. If its quote is really on the cited page the evidence is attached;
  otherwise it is saved without evidence and says so, so you can add the source before publishing. A suggestion
  rejected for being in the wrong language is saved in the language it is actually written in.
- **Ask for new suggestions** (tick box beside Generate on Documents). Normally generating the same PDF again returns
  the same questions (the saved answer is reused). Ticked, Gemini is asked afresh (new random seed, more varied
  wording; `GEMINI_FRESH_TEMPERATURE` in backend/.env, default 0.9), so each run can add new questions to the history.
- **Download (Excel)** of all suggestions, for one PDF or everything, with the check result, reason and review status.
- Documents: each PDF links to "All questions generated from this PDF", and the result line offers "See the N rejected".
- A failed generation (nothing passed the checks) still keeps its suggestions, marked "nothing saved".
- Database: new `generated_questions` table, created automatically at startup. History starts with v18 generations.
- Tests: `tests/test_history.py`.

## 17 December 2026 (v17): Processing steps page

- **New sidebar page: Behind the scenes → Processing steps.** Every PDF upload, questionnaire generation and evidence
  extraction is recorded as a run you can open later, step by step:
  1. **Read the document's text**: each page's characters, printed page number, CKD/UACR score, the terms found and
     the start of its text.
  2. **Choose the pages to send**: which pages were sent or skipped, and why (no CKD/UACR terms, or lower score
     than the page limit).
  3. **Prepare the page text / Cut the pages into parts**: how much of each page went in (6,500 characters per page and
     85,000 per request for questionnaires; 30,000-character parts for evidence), with the exact text sent.
  4. **Build the prompt**: size of the instructions and of the document text, about how many tokens, and the full
     prompt exactly as sent (Copy button).
  5. **Ask Gemini**: model, whether the answer came fresh or from the saved answers (`data/gemini_cache`), time
     waited, attempts, temperature and seed, and Gemini's raw reply.
  6. **Check every suggestion**: each question (or passage) Gemini suggested, marked kept, reused or rejected, with
     the reason (quote not on the cited page, wrong language, duplicate of Q0012, off topic…).
  7. **Save**: what was stored.
  Uploads show the file check, text extraction, where printed page numbers came from, the page scores and the
  scanned-PDF check. Failed runs show the step where they stopped and the error.
- Summaries and key numbers are always visible; tables, the prompt and Gemini's reply stay folded under **Show details**
  until you want them (**Expand all** opens everything). A running generation or extraction updates live.
- **Tidier result on Documents.** After generating, one line: "✓ 12 questions in Telugu · 3 rejected" with
  **Review questions →** and **See every step**. A failed generation shows its error with the same link. Each document
  also has a "Processing steps for this document →" link.
- The last 300 runs are kept (**Clear history** deletes them; documents, questions and answers are not touched).
- Database: new `pipeline_runs` table, created automatically at startup.
- Tests: `tests/test_processing_steps.py`.

## 17 December 2026 (v16): questionnaires in eight languages

- **Generate directly in a language.** On **Documents**, choose the language in the box beside **Generate patient
  questionnaire**: English, Telugu (తెలుగు), Hindi (हिन्दी), Kannada (ಕನ್ನಡ), Odia (ଓଡ଼ିଆ), Tamil (தமிழ்),
  Bengali (বাংলা) or Nepali (नेपाली). Gemini writes the title, questions, answer options and consent statement
  straight in that language, as a health worker would ask a patient. Nothing is translated from English.
  - Each question still cites its exact quote from the PDF in the document's own language, so the quote check and
    **Check page** work as before.
  - Every non-English question carries an **English meaning** for reviewers who do not read the language. It is
    shown on Review questions, Publish, Responses and in the export, never to respondents.
  - A question that comes back in the wrong script (for example English when Telugu was asked for) or without an
    English meaning is rejected, like an unverified quote. (Hindi and Nepali share the Devanagari script, so the
    check cannot tell those two apart.)
  - **Rewrite with AI** keeps a question in its own language.
- **One questionnaire, one language.** Questions and questionnaires record their language; a questionnaire only
  accepts questions in its language. Review questions has a **Language** filter; Write a question has a language
  choice. The language is frozen in each published version.
- **Respondents see their language everywhere.** The public form shows the app's own words too (Yes/No, Don't
  know, consent tick box, area type, Submit, thank-you page) in the questionnaire's language. In the Field portal
  the answer buttons are in that language; the field worker's own controls stay in English. The words are in
  `backend/app/i18n.py`: have a native speaker check them once and edit them there if needed.
- **Fonts included.** Noto fonts for all seven Indian scripts are bundled with the app, so phones without Odia or
  Kannada fonts still show the questions correctly. **Download form (PDF)** prints the form in the questionnaire's
  language, with its headings in that language too.
- **Analysis.** Exports have `language` and `question_english` columns, and the Analysis page has a
  "Comparison by questionnaire language" table. Variables stay in English, so answers to the Telugu and Hindi
  versions of a question pool under the same variable.
- English generation is unchanged and saved Gemini answers for English documents are still reused.
- Database: new `language` columns on questions, questionnaires and published versions and `text_en` on questions,
  added automatically at startup (existing questions become English).
- Tests: `tests/test_languages.py`.

## 16 December 2026 (v15): download the published form

- **Download form (PDF)** on **3 · Publish**: open a published version and click the button to get the blank,
  printable questionnaire — title, version, respondent details, consent with tick boxes, and every question with
  its answer boxes (Yes/No, choices, scale, number line, Don't know / Not applicable). No responses, no Excel.
- API: `GET /api/admin/versions/{id}/form.pdf`. Test: `tests/test_form_download.py`.

## 16 December 2026 (v14): document actions and 1 GB uploads

- **Upload limit is 1 GB per PDF** (`MAX_UPLOAD_MB=1024`). Each file shows its own progress bar with a **Cancel**
  button, then "reading pages" while the text is extracted. Files are sent one at a time.
- **Delete works after questions were generated.** Before, Delete was refused once any question cited the document.
  Delete now explains what depends on the document and removes it together with its draft questions and evidence
  (and any unpublished questionnaire left empty). Only documents whose questions are in a published questionnaire
  or already have answers are protected; mark those as superseded instead.
- **New document actions:** Open PDF, Download, Clear evidence, **Stop extraction** (while extracting; it stops after
  the current part), and checkboxes with **Select all** / **Delete selected**.
- Fixed in v13's reuse: a question is reused on a re-run only if it came from the same document.
- Tests: delete with questions, protected delete, clear evidence, Stop.

## 16 December 2026 (v13): large PDFs and repeatable questions

- **PDFs larger than 60 MB are accepted.** The limit was raised to 500 MB (1 GB from v14) and can be changed with
  `MAX_UPLOAD_MB` in `backend/.env`. Uploads are written to disk in 1 MB pieces instead of being held in memory,
  so large files do not exhaust the computer's memory. Folder import uses the same path.
- **The same PDF gives the same questions every time.** Before, each run could return different questions and a
  different number of them, for two reasons, both fixed:
  1. Gemini picks its words at random. Requests now use a fixed seed and temperature 0, and every answer is saved in
     `data/gemini_cache`; the same request (same pages, same model, same settings) returns the saved answer.
  2. On a second run, questions already saved were thrown away as "duplicates", so the count dropped. They are now
     reused, along with their evidence, and if the result matches an existing questionnaire that questionnaire is
     shown instead of a duplicate being made.
  For fresh questions, delete `data/gemini_cache` or set `GEMINI_CACHE=0`.
- Tests: `tests/test_large_and_repeat.py` (75 MB upload, over-limit refusal, three identical runs, cache and seed).

## 15 December 2026 (v12): final review fixes

Found during a full check of every page and feature (see `TEST_REPORT.md`):
- **First run on a new database showed an error (HTTP 500).** The first page load sends several requests at once and
  each tried to create the built-in administrator. It is now created at startup, and creating it is safe if two
  requests race.
- **"Publish" sidebar badge never cleared.** It counted every ready questionnaire, including ones already published and
  unchanged. It now counts only questionnaires that are ready and never published or changed since their last version.
- **Dashboard "Active public links"** no longer counts links that are full or expired. The link table shows the state
  (active, full, expired, disabled) instead of just "inactive".
- **Write a question** now defaults to the CKD patient group (it defaulted to Doctor).
- **Extract evidence** says how many passages were already saved, instead of reporting "0 saved" with no reason.
- README brought up to date (sidebar navigation, Publish anyway, no "Where you are" card).
- Tests: `tests/test_final_checks.py` (badge count, link states, advanced generator, duplicate evidence, first-run burst).

## 15 December 2026 (v11): institute logo and blue theme

- The Sri Sathya Sai Institute of Higher Learning logo is the app's logo: in the top bar, as the browser-tab icon
  (`frontend/public/favicon.png`) and in the header of public survey links (`frontend/public/logo.png`).
- The colour theme is blue instead of teal everywhere (top bar, buttons, links, highlights, form focus).

## 15 December 2026 (v10): Dashboard without "Where you are"

- Removed the "Where you are" step cards from the Dashboard; the left sidebar is the one place for the steps
  (its amber counts still show what needs attention). The number tiles and Gemini check stay.

## 15 December 2026 (v9): one navigation, on the left

- The **Admin portal | Field survey** switch is gone from the top bar, so the left sidebar is the only navigation.
  - The Field portal is opened from **Field survey portal →** at the bottom of the sidebar (or the Dashboard button).
  - The Field portal has no sidebar, so its top bar shows a single **← Admin portal** button to come back.

## 15 December 2026 (v8): publish without full review

- **Publish anyway.** On the Publish page the button stays clickable when questions are not fully reviewed
  (question not approved, source page not checked, or variable not approved). It opens a warning that lists what
  was skipped, and you must tick "I understand…" before **Publish without review** works.
  - The version is saved with `reviewed = false`, shows a "⚠ not fully reviewed (N questions)" badge, and its
    approval note starts with "[Published without full review: …]". Each frozen question keeps its open issues.
  - Rejected questions and questions citing a superseded edition still block publishing (remove them first).
  - The normal path is unchanged: with all three ticks, Publish works as before with no warning.
- **Approve without review warning.** On Review questions, approving selected questions whose source page is not
  checked first asks "Approve without reviewing?".
- Database: new `reviewed` column on published versions, added automatically to existing databases at startup.
- Tests: `tests/test_publish_anyway.py`.

## 15 December 2026 (v7): login removed

- Login can no longer be switched on from `backend/.env`: `LOGIN_REQUIRED` is ignored, so the app always opens
  straight into the Admin portal. The login code is kept; set `LOGIN_ENABLED = True` in `backend/app/config.py`
  to restore it later.
- Field workers still pick their name in the Field portal (no password), so each survey records who collected it.

## 15 December 2026 (v6): login off, rebuilt frontend

- **Login removed for now.** The app opens straight into the Admin portal. A switch in the top bar opens the Field
  survey portal, where the field worker picks their name (remembered on that device). Field workers need no password.
  `LOGIN_REQUIRED=1` in `backend/.env` brings back the old login exactly as before.
  - Backend: with login off, admin routes use a built-in `local-admin` account (random password, never offered for
    login) and field routes take the worker from the `X-Field-Worker` header. The first-admin setup ignores
    `local-admin`, so switching login on later still asks you to create a real administrator.
- **New layout.** Sidebar grouped by the five steps, with a count of what needs attention on each page; page headers
  explaining each step; works on phones (menu button).
- **New pages**
  - **Evidence**: all passages from all documents with filters (document, domain, checked / not checked, search) and
    the page check.
  - **Responses**: every survey with filters and progress; click one to read its answers question by question
    (new `GET /api/admin/surveys/{id}`); consent withdrawal moved here.
- **Features that had no button before**
  - **Extract evidence** on each document (the existing background evidence extraction), with live progress.
  - Public links: choose expiry (7/30/90/365 days or never) and a response limit; copy/open the new link; link table
    with expiry and status.
  - Rename field workers; "Open Field portal as this worker".
- **Other improvements**
  - Documents: drag-and-drop upload, search, folder import tucked away.
  - Publish: **Preview** a draft or a published version as the respondent sees it; "Share link / assign field
    workers →" from a version. Versions now return their own frozen consent text.
  - Variables: filter by status.
  - Analysis: headline numbers, bar charts of favourable % by variable (lowest first) and of each multiple-choice /
    rating question, tables collapsible below.
  - Field portal: today's count, clearer home screen.
- Tests: the existing tests run in login mode; new `tests/test_no_login.py` covers login-off mode, field-worker
  selection, survey detail and the reserved `local-admin` name.

## 15 December 2026 (later): CKD/UACR-only field questions

- **Generation stays on CKD/UACR.**
  - Only pages that mention CKD/UACR terms are sent to Gemini (new terms: ACR, urine albumin, microalbumin,
    dipstick). Pages are scored at generation time, so documents uploaded earlier benefit too.
  - The prompt asks for field questions along the patient's screening steps (awareness → advised → tested →
    result → referral → follow-up, plus delays, costs and barriers), with units and periods in number
    questions, and forbids other diseases.
  - A question is rejected if neither its quote nor its wording mentions a CKD/UACR term.
  - A document with no kidney content gives a clear message instead of questions.
- **UACR / General CKD label** on every question, a Topic filter, and the topic mix on the Questions page.
- The "By variable (System Dynamics inputs)" table on Analysis is renamed "Yes/No answers by variable".
- (System dynamics roles and the parameter export were tried and then removed for now.)

## 15 December 2026: clearer question review and publishing

- **Questions page rebuilt around reviewing.**
  - "Show questions from" lets you look at one questionnaire (one generated batch), all questions, or questions
    not yet in any questionnaire.
  - Tabs with counts: Needs review / Approved / Rejected / All. Rejected questions are out of the way.
  - A progress bar shows "N of M ready to publish" and what is left.
  - Every question shows a three-step checklist (1 variable approved, 2 source page checked, 3 question
    approved), with the button for each missing step next to it.
  - "Approve question + variable" does both in one click when the variable is still suggested.
  - Answer options are shown as chips, so you see what the respondent will see.
  - Search by code, wording or variable.
- **Selection bar.** Tick questions (or "Select all shown") and a bar stays at the bottom of the screen: Approve
  (optionally with their suggested variables), Reject, Add to questionnaire, Clear.
- **After generating**, the Documents page shows what was created and rejected, with a
  "Review these N questions →" button that opens exactly that batch.
- **Publish page.**
  - Each questionnaire shows a readiness list (which question still needs what), a "Review these questions"
    link, and a one-click "Remove rejected questions".
  - Publish stays disabled until everything is ready.
  - The question picker shows the chosen questions in order, with ↑ ↓ ✕ controls. It can include
    not-yet-approved questions, clearly marked.
- **Dashboard "Where you are"**: the five workflow steps, with what is done, what is left, and the next step
  highlighted.
- Backend: one shared readiness rule (`question_issues`) drives the checklist, the readiness list and the publish
  check, so they always agree. `POST /questions/status` accepts `approve_variables`.

## 13 December 2026

1. **Tests fixed.** The stand-in for Gemini now returns `evidence_ids`, as the real model is asked to, so the
   full workflow test passes again. Publishing in that test now also confirms the source page.
2. **New tests** (`backend/tests/test_review_fixes.py`) cover the main workflow that had none:
   - generating a patient questionnaire from a document, including rejection of made-up quotes, wrong pages
     and invalid answer options
   - public participant links: consent, required answers, invalid answers, revocation
   - every fix below, plus analytics and Excel/CSV exports
3. **AI-created variables start as "suggested"** (they were saved as approved). Their questions cannot be
   approved until a researcher approves the variable.
4. **Printed page numbers.** Each page stores the number printed on it, detected from the PDF's page labels or
   its header/footer. Evidence shows "PDF page N (printed p. X)". Reviewers can open the PDF at that page,
   correct the number and mark it checked. Publishing is blocked until every cited page is checked.
5. **Source details and superseded editions.** Documents now record issuer, year/version, edition,
   jurisdiction, and whether they are the current edition or superseded (optionally by which document).
   Superseded editions cannot be analysed or used to generate questions, their evidence is not offered for new
   questions, and questions citing them cannot be published.
6. **STARTER_DOCUMENTS.md** reordered by usefulness for UACR questions, with the sources that actually state
   ACR content first, plus notes on the weaker ones.
8. **New answer types:** multiple choice (one answer) and rating scale (3–10 labelled points). They appear in the
   question editor, both survey forms, the Gemini patient-questionnaire generator, the Analysis page
   (`choice_summary`, rating means in `numeric_summary`) and the exports (`response_label`, `options`).

Also:
- An existing database is upgraded automatically at startup (new columns are added, existing data is kept).
- A "Write a question" button is now always visible on the Questions page.
- `backend/.env.example` no longer contains an API key.

Not changed (deployment item 7 from the review): first-admin setup, folder import and the public-form
safeguards behave as before. They are fine on your own computer, but need attention before hosting the app
online.
