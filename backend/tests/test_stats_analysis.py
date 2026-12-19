"""Analysis, checked number by number against hand-worked values and an independent scipy calculation.

The dataset is built so the expected results are known exactly:
  rural  42 people: aware 10 yes / 30 no / 2 don't know, visits = 1, place = option 1, rating = 2
  urban  40 people: aware 30 yes / 10 no,               visits = 3, place = option 2, rating = 4
  tribal  4 people: aware  3 yes /  1 no,               visits = 2, place = option 3, rating = 3
Rural vs urban "aware" is the 2×2 table [[10, 30], [30, 10]]: chi-square = 80·(10·10 − 30·30)² / 40⁴ = 20.0.
"""
import io
import math
import os
import tempfile
from datetime import date, timedelta

os.environ.setdefault("CKD_DATA_DIR", tempfile.mkdtemp())

import numpy as np  # noqa: E402
import openpyxl  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from scipy import stats as sp  # noqa: E402

from app import config  # noqa: E402
from app.main import app  # noqa: E402
from app.services import stats  # noqa: E402


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


# ---------- pure functions ----------
def test_wilson_interval():
    low, high = stats.wilson(10, 40)  # p = 0.25
    p, n, z = 0.25, 40, 1.959964
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    assert (low, high) == (round(100 * (centre - half), 1), round(100 * (centre + half), 1)) == (14.2, 40.2)
    assert stats.wilson(0, 10) == (0.0, 27.8)  # never below 0, unlike the simple formula
    assert stats.wilson(10, 10) == (72.2, 100.0)
    assert stats.wilson(0, 0) == (None, None)


def test_benjamini_hochberg():
    q = stats.bh([0.01, 0.04, 0.03, 0.2, None])
    assert [round(x, 4) for x in q[:4]] == [0.04, 0.0533, 0.0533, 0.2] and q[4] is None
    assert stats.bh([]) == [] and stats.bh([None]) == [None]


def test_table_tests():
    big = stats.test_table(np.array([[10, 30], [30, 10]]))
    assert big["test"] == "Chi-square" and big["statistic"] == 20.0 and big["df"] == 1
    assert math.isclose(big["p"], sp.chi2.sf(20.0, 1)) and big["cramers_v"] == 0.5
    small = stats.test_table(np.array([[3, 1], [1, 3]]))  # expected counts 2: Fisher's exact
    assert small["test"] == "Fisher's exact" and math.isclose(small["p"], sp.fisher_exact([[3, 1], [1, 3]])[1])
    sparse = stats.test_table(np.array([[10, 30], [30, 10], [3, 1]]))
    assert sparse["test"] == "Chi-square" and "below 5" in sparse["warning"]
    assert stats.test_table(np.array([[5, 5]])) is None  # one group: nothing to compare
    assert stats.test_table(np.array([[5, 0], [7, 0]])) is None  # everyone gave the same answer
    assert stats.effect_words(0.05) == "negligible" and stats.effect_words(0.5) == "large"


# ---------- the whole page, through the API ----------
@pytest.fixture(scope="module")
def c():
    config.LOGIN_REQUIRED_OVERRIDE = False
    with TestClient(app) as client:
        yield client
    config.LOGIN_REQUIRED_OVERRIDE = None


@pytest.fixture(scope="module")
def survey(c):
    """Publish a 5-question questionnaire and submit the 86 responses described at the top."""
    def variable(name):
        return ok(c.post("/api/admin/variables", json={"name": name, "definition": f"{name} definition",
                                                       "measurement": "Share of answers", "domain_id": 1}))["id"]
    def question(text, name, kind="yes_no", options=()):
        return ok(c.post("/api/admin/questions", json={"text": text, "variable_id": variable(name),
                                                       "respondent_group": "community_member", "response_type": kind,
                                                       "options": list(options)}))["id"]
    ids = {"aware": question("Have you heard of the kidney urine test?", "AdvAware"),
           "tested": question("Have you had the kidney urine test?", "AdvTested"),
           "visits": question("How many clinic visits last year?", "AdvVisits", "number"),
           "place": question("Where would you go for the test?", "AdvPlace", "single_choice",
                             ["Health centre", "Hospital", "Private lab"]),
           "rating": question("How easy is it to get tested?", "AdvEase", "scale",
                              ["Very hard", "Hard", "Neither", "Easy", "Very easy"])}
    ok(c.post("/api/admin/questions/status", json={"ids": list(ids.values()), "status": "approved"}))
    qn = ok(c.post("/api/admin/questionnaires", json={"title": "Advanced analysis survey", "respondent_group": "community_member",
                                                      "consent_text": "Do you agree to take part in this survey?",
                                                      "question_ids": list(ids.values())}))
    version = ok(c.post(f"/api/admin/questionnaires/{qn['id']}/publish",
                        json={"approved_by": "Dr Tester", "skip_review": True}))["versions"][-1]["id"]
    token = ok(c.post(f"/api/admin/versions/{version}/public-links", json={}))["path"].rsplit("/", 1)[1]

    def submit(setting, aware, tested, visits, place, rating):
        ok(c.post(f"/api/public/forms/{token}/submit", json={"consent_given": True, "setting": setting, "answers": {
            ids["aware"]: aware, ids["tested"]: tested, ids["visits"]: str(visits), ids["place"]: place,
            ids["rating"]: rating}}))
    for aware, tested, n in [("yes", "yes", 8), ("yes", "no", 2), ("no", "yes", 3), ("no", "no", 27), ("dont_know", "no", 2)]:
        for _ in range(n):
            submit("rural", aware, tested, 1, "1", "2")
    for aware, tested, n in [("yes", "yes", 22), ("yes", "no", 8), ("no", "yes", 2), ("no", "no", 8)]:
        for _ in range(n):
            submit("urban", aware, tested, 3, "2", "4")
    for aware, tested, n in [("yes", "yes", 3), ("no", "no", 1)]:
        for _ in range(n):
            submit("tribal", aware, tested, 2, "3", "3")
    return {"version": version, "ids": ids}


def code(c, survey, key):
    q = next(q for q in ok(c.get("/api/admin/questions")) if q["id"] == survey["ids"][key])
    return q["code"]


def test_summary_counts_and_intervals(c, survey):
    data = ok(c.get(f"/api/admin/analytics?version_id={survey['version']}"))
    assert data["surveys"] == 86
    assert data["by_setting"] == {"rural": 42, "urban": 40, "tribal": 4}
    assert data["by_collection"] == {"Participant link": 86}
    aware = next(r for r in data["variable_summary"] if r["variable"] == "AdvAware")
    assert (aware["yes"], aware["no"], aware["dont_know"], aware["answered_yes_no"]) == (43, 41, 2, 84)
    assert aware["favourable_percent"] == round(100 * 43 / 84, 1)
    assert (aware["favourable_ci_low"], aware["favourable_ci_high"]) == stats.wilson(43, 84)
    visits = next(r for r in data["numeric_summary"] if r["variable"] == "AdvVisits")  # 42 ones, 4 twos, 40 threes: 43rd and 44th values are 2
    assert visits["n"] == 86 and visits["median"] == 2.0 and visits["mean"] == round((42 + 3 * 40 + 2 * 4) / 86, 2)
    place = {r["answer"]: r["count"] for r in data["choice_summary"] if r["variable"] == "AdvPlace"}
    assert place == {"Health centre": 42, "Hospital": 40, "Private lab": 4}
    assert {q["question_code"] for q in data["questions"]} >= {code(c, survey, "aware"), code(c, survey, "tested")}


def test_filters(c, survey):
    v = survey["version"]
    assert ok(c.get(f"/api/admin/analytics?version_id={v}&setting=rural"))["surveys"] == 42
    assert ok(c.get(f"/api/admin/analytics?version_id={v}&collected=link"))["surveys"] == 86
    assert ok(c.get(f"/api/admin/analytics?version_id={v}&collected=field"))["surveys"] == 0
    today = date.today()
    assert ok(c.get(f"/api/admin/analytics?version_id={v}&date_from={today - timedelta(days=1)}"))["surveys"] == 86
    assert ok(c.get(f"/api/admin/analytics?version_id={v}&date_to={today - timedelta(days=1)}"))["surveys"] == 0
    assert c.get(f"/api/admin/analytics?version_id={v}&date_from=17-12-2026").status_code == 422
    assert c.get(f"/api/admin/analytics?version_id={v}&setting=coastal").status_code == 422


def test_compare_two_areas(c, survey):
    """Rural vs urban only: the hand-worked chi-square of 20.0."""
    v = survey["version"]
    r = ok(c.get(f"/api/admin/analysis/compare?factor=setting&version_id={v}&setting=rural"))
    assert r["levels"] == ["rural"] and all(x["p"] is None for x in r["yes_no"])  # one group: no test
    full = ok(c.get(f"/api/admin/analysis/compare?factor=setting&version_id={v}"))
    assert full["levels"] == ["rural", "tribal", "urban"]
    aware = next(x for x in full["yes_no"] if x["variable"] == "AdvAware")
    groups = {g["level"]: g for g in aware["groups"]}
    assert (groups["rural"]["yes"], groups["rural"]["n"]) == (10, 40)  # the 2 don't know are left out
    assert groups["rural"]["yes_percent"] == 25.0 and (groups["rural"]["ci_low"], groups["rural"]["ci_high"]) == (14.2, 40.2)
    assert "below 5" in aware["warning"]  # the tribal group is tiny
    expected = sp.chi2_contingency(np.array([[10, 30], [3, 1], [30, 10]]), correction=False)
    assert math.isclose(aware["statistic"], round(expected[0], 3)) and aware["df"] == 2
    assert math.isclose(aware["p"], float(f"{expected[1]:.4g}"))
    assert aware["significant"] is True and aware["effect"] in ("medium", "large")


def test_compare_numbers_and_choices(c, survey):
    full = ok(c.get(f"/api/admin/analysis/compare?factor=setting&version_id={survey['version']}"))
    visits = next(x for x in full["numeric"] if x["variable"] == "AdvVisits")
    assert visits["test"] == "Kruskal-Wallis" and visits["df"] == 2
    expected = sp.kruskal([1] * 42, [2] * 4, [3] * 40)
    assert math.isclose(visits["p"], float(f"{expected.pvalue:.4g}"))
    assert {g["level"]: g["median"] for g in visits["groups"]} == {"rural": 1.0, "tribal": 2.0, "urban": 3.0}
    rating = next(x for x in full["numeric"] if x["variable"] == "AdvEase")  # ordered scale: compared as numbers
    assert rating["test"] == "Kruskal-Wallis"
    place = next(x for x in full["choice"] if x["variable"] == "AdvPlace")
    assert place["test"] == "Chi-square" and place["df"] == 4
    assert {g["level"]: g["counts"] for g in place["groups"]} == {"rural": [42, 0, 0], "tribal": [0, 0, 4], "urban": [0, 40, 0]}
    # Benjamini-Hochberg across every test on the page
    rows = full["yes_no"] + full["choice"] + full["numeric"]
    tested = [x for x in rows if x["p"] is not None]
    assert full["tested"] == len(tested) and all(x["q"] >= x["p"] for x in tested)
    two = ok(c.get(f"/api/admin/analysis/compare?factor=setting&version_id={survey['version']}&date_from=2000-01-01"))
    assert two["tested"] == full["tested"]


def test_crosstab(c, survey):
    v, a, b = survey["version"], code(c, survey, "aware"), code(c, survey, "tested")
    x = ok(c.get(f"/api/admin/analysis/crosstab?a={a}&b={b}&version_id={v}"))
    assert x["n"] == 84 and x["rows"] == ["No", "Yes"] and x["columns"] == ["No", "Yes"]
    assert x["counts"] == [[36, 5], [10, 33]]  # aware no: 36 not tested, 5 tested; aware yes: 10 / 33
    assert x["row_percent"][1] == [round(100 * 10 / 43, 1), round(100 * 33 / 43, 1)]
    chi2, p, _, _ = sp.chi2_contingency(np.array([[36, 5], [10, 33]]), correction=False)
    assert x["test"] == "Chi-square" and math.isclose(x["statistic"], round(chi2, 3))
    assert x["significant"] is True and "significantly related" in x["summary"]
    unknown = ok(c.get(f"/api/admin/analysis/crosstab?a={a}&b={b}&version_id={v}&include_unknown=true"))
    assert unknown["n"] == 86 and "Don't know" in unknown["rows"]
    assert c.get(f"/api/admin/analysis/crosstab?a={a}&b={a}&version_id={v}").status_code == 400
    empty = ok(c.get(f"/api/admin/analysis/crosstab?a={a}&b={b}&version_id={v}&collected=field"))
    assert empty["n"] == 0 and empty["p"] is None


def test_excel_has_the_tests(c, survey):
    r = c.get(f"/api/admin/export/excel?version_id={survey['version']}&setting=urban")
    book = openpyxl.load_workbook(io.BytesIO(r.content))
    assert "compare_by_setting" not in book.sheetnames  # one area only: nothing to compare
    assert book["responses"].max_row - 1 == 40 * 5
    book = openpyxl.load_workbook(io.BytesIO(c.get(f"/api/admin/export/excel?version_id={survey['version']}").content))
    sheet = book["compare_by_setting"]
    header = [cell.value for cell in sheet[1]]
    assert {"group", "yes_percent", "ci_low", "ci_high", "test", "p", "q_bh", "cramers_v"} <= set(header)
    assert "favourable_ci_low" in [cell.value for cell in book["variable_summary"][1]]
