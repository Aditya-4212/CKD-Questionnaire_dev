"""Statistics for the Analysis page: filters, confidence intervals, group comparisons and cross-tabulations.

Methods (standard, stated on the page next to each result):
- 95% confidence interval for a percentage: Wilson score interval (behaves well for small n and 0% / 100%).
- Yes/No or multiple-choice answers compared across groups: Pearson's chi-square test of independence. For a 2×2
  table with any expected count below 5, Fisher's exact test instead. Effect size: Cramér's V.
- Numbers and rating scales compared across groups: Mann-Whitney U test (2 groups) or Kruskal-Wallis test (3 or more),
  which do not assume normal distributions.
- Many questions tested at once: Benjamini-Hochberg adjusted p-values ("q"), so about 5% of the results called
  significant at q < 0.05 are expected to be false alarms, instead of many more.
"Don't know" and "Not applicable" are left out of every test and percentage. Results describe the people surveyed,
not the population.
"""
import math

import numpy as np
import pandas as pd
from scipy import stats as sp

UNKNOWN = {"dont_know", "na"}
FACTORS = {"setting": "Area type", "respondent_group": "Respondent group", "language": "Language",
           "collection": "Collected by (link or field worker)", "field_worker": "Field worker"}
ALPHA = 0.05


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float | None, float | None]:
    """95% Wilson score interval for k successes out of n, as percentages."""
    if not n:
        return None, None
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return round(100 * max(0.0, centre - half), 1), round(100 * min(1.0, centre + half), 1)


def bh(pvalues: list[float | None]) -> list[float | None]:
    """Benjamini-Hochberg adjusted p-values (None stays None)."""
    idx = [i for i, p in enumerate(pvalues) if p is not None]
    m = len(idx)
    out: list[float | None] = [None] * len(pvalues)
    if not m:
        return out
    order = sorted(idx, key=lambda i: pvalues[i])
    running = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        running = min(running, pvalues[i] * m / rank)
        out[i] = min(running, 1.0)
    return out


def with_collection(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.copy()
    frame["collection"] = np.where(frame.field_worker == "Public link", "Participant link", "Field worker")
    return frame


def filter_frame(frame: pd.DataFrame, setting: str | None = None, collected: str | None = None,
                 date_from: str | None = None, date_to: str | None = None) -> pd.DataFrame:
    """Keep the answers matching the page's filters. collected: 'link', 'field' or a field worker's username.
    Dates are YYYY-MM-DD and inclusive."""
    if frame.empty:
        return frame
    keep = pd.Series(True, index=frame.index)
    if setting:
        keep &= frame.setting == setting
    if collected == "link":
        keep &= frame.field_worker == "Public link"
    elif collected == "field":
        keep &= frame.field_worker != "Public link"
    elif collected:
        keep &= frame.field_worker == collected
    day = frame.submitted_at_utc.str[:10]
    if date_from:
        keep &= day >= date_from
    if date_to:
        keep &= day <= date_to
    return frame[keep]


def test_table(table: np.ndarray) -> dict | None:
    """Independence test for a contingency table (rows = groups, columns = answers)."""
    table = np.asarray(table, dtype=float)
    table = table[table.sum(axis=1) > 0][:, table.sum(axis=0) > 0]
    if table.ndim != 2 or table.shape[0] < 2 or table.shape[1] < 2:
        return None
    n = table.sum()
    chi2, p, df, expected = sp.chi2_contingency(table, correction=False)
    v = math.sqrt(chi2 / (n * (min(table.shape) - 1))) if n else None
    result = {"test": "Chi-square", "statistic": round(float(chi2), 3), "df": int(df), "p": float(p),
              "cramers_v": round(v, 3) if v is not None else None, "min_expected": round(float(expected.min()), 2),
              "warning": ""}
    if table.shape == (2, 2) and expected.min() < 5:
        result.update(test="Fisher's exact", statistic=None, df=None, p=float(sp.fisher_exact(table)[1]))
    elif (expected < 5).mean() > 0.2:
        result["warning"] = "More than 20% of expected counts are below 5: treat this result with caution."
    return result


def effect_words(v: float | None) -> str:
    if v is None:
        return ""
    return "negligible" if v < 0.1 else "small" if v < 0.3 else "medium" if v < 0.5 else "large"


def compare(frame: pd.DataFrame, factor: str) -> dict:
    """Every question compared across the levels of one factor (e.g. rural / urban / tribal)."""
    frame = with_collection(frame)
    if factor not in FACTORS or frame.empty:
        return {"factor": factor, "label": FACTORS.get(factor, factor), "levels": [], "yes_no": [], "choice": [],
                "numeric": []}
    levels = sorted(frame[factor].dropna().unique().tolist())
    yes_no, choice, numeric = [], [], []
    keys = ["question_code", "question", "variable", "response_type"]
    for (code, text, variable, kind), g in frame.groupby(keys, sort=True):
        known = g[~g.response.isin(UNKNOWN)]
        if kind == "yes_no":
            groups, table = [], []
            for level in levels:
                part = known[known[factor] == level]
                yes, no = int((part.response == "yes").sum()), int((part.response == "no").sum())
                if yes + no == 0:
                    continue
                low, high = wilson(yes, yes + no)
                groups.append({"level": level, "n": yes + no, "yes": yes, "no": no,
                               "yes_percent": round(100 * yes / (yes + no), 1), "ci_low": low, "ci_high": high})
                table.append([yes, no])
            yes_no.append({"question_code": code, "question": text, "variable": variable, "groups": groups,
                           **(test_table(np.array(table)) or {"test": None, "p": None})})
        elif kind == "single_choice":  # rating scales are ordered: compared as numbers below
            options = [o for o in (g.options.iloc[0] or "").split(" | ") if o]
            groups, table = [], []
            for level in levels:
                part = known[known[factor] == level]
                counts = [int((part.response == str(i)).sum()) for i in range(1, len(options) + 1)]
                if sum(counts):
                    groups.append({"level": level, "n": sum(counts), "counts": counts})
                    table.append(counts)
            choice.append({"question_code": code, "question": text, "variable": variable, "options": options,
                           "groups": groups, **((test_table(np.array(table)) if table else None) or {"test": None, "p": None})})
        if kind in ("number", "scale"):
            values = known.assign(value=pd.to_numeric(known.response, errors="coerce")).dropna(subset=["value"])
            samples, groups = [], []
            for level in levels:
                x = values[values[factor] == level].value
                if len(x):
                    samples.append(x.to_numpy())
                    groups.append({"level": level, "n": int(len(x)), "median": round(float(x.median()), 2),
                                   "mean": round(float(x.mean()), 2)})
            row = {"question_code": code, "question": text, "variable": variable, "groups": groups, "test": None, "p": None}
            usable = [s for s in samples if len(s)]
            if len(usable) >= 2 and len(np.unique(np.concatenate(usable))) > 1:
                if len(usable) == 2:
                    stat, p = sp.mannwhitneyu(usable[0], usable[1], alternative="two-sided")
                    row.update(test="Mann-Whitney U", statistic=round(float(stat), 3), p=float(p))
                else:
                    stat, p = sp.kruskal(*usable)
                    row.update(test="Kruskal-Wallis", statistic=round(float(stat), 3), df=len(usable) - 1, p=float(p))
            numeric.append(row)
    rows = yes_no + choice + numeric
    for row, q in zip(rows, bh([r.get("p") for r in rows])):
        row["q"] = q
        row["significant"] = q is not None and q < ALPHA
        row["effect"] = effect_words(row.get("cramers_v"))
        for key in ("p", "q"):
            if row.get(key) is not None:
                row[key] = float(f"{row[key]:.4g}")
    return {"factor": factor, "label": FACTORS[factor], "levels": levels, "yes_no": yes_no, "choice": choice,
            "numeric": numeric, "tested": sum(1 for r in rows if r.get("p") is not None),
            "significant": sum(1 for r in rows if r["significant"])}


def questions(frame: pd.DataFrame) -> list[dict]:
    """Questions that can be cross-tabulated (Yes/No, choice, rating)."""
    usable = frame[frame.response_type.isin(["yes_no", "single_choice", "scale"])]
    seen = usable.drop_duplicates("question_code")[["question_code", "question", "response_type"]]
    return seen.sort_values("question_code").to_dict("records")


def crosstab(frame: pd.DataFrame, a: str, b: str, include_unknown: bool = False) -> dict:
    """How the answers to question a relate to the answers to question b, in the same surveys."""
    if a == b:
        raise ValueError("Choose two different questions")
    part = frame[frame.question_code.isin([a, b])]
    if not include_unknown:
        part = part[~part.response.isin(UNKNOWN)]
    wide = part.pivot_table(index="survey_id", columns="question_code", values="response_label", aggfunc="first")
    texts = dict(zip(frame.question_code, frame.question))
    if a not in wide or b not in wide:
        return {"a": a, "b": b, "a_text": texts.get(a, a), "b_text": texts.get(b, b), "n": 0, "rows": [], "columns": [],
                "counts": [], "row_percent": [], "test": None, "p": None}
    wide = wide.dropna(subset=[a, b])
    table = pd.crosstab(wide[a], wide[b])
    counts = table.to_numpy()
    result = test_table(counts) or {"test": None, "p": None}
    n = int(counts.sum())
    row_percent = [[round(100 * c / r.sum(), 1) if r.sum() else None for c in r] for r in counts]
    out = {"a": a, "b": b, "a_text": texts.get(a, a), "b_text": texts.get(b, b), "n": n,
           "rows": [str(x) for x in table.index], "columns": [str(x) for x in table.columns],
           "counts": counts.astype(int).tolist(), "row_percent": row_percent, **result,
           "effect": effect_words(result.get("cramers_v"))}
    if out.get("p") is not None:
        out["significant"] = out["p"] < ALPHA
        out["p"] = float(f"{out['p']:.4g}")
        out["summary"] = (f"Among {n} people who answered both, the answers are "
                          + ("" if out["significant"] else "not ") + f"significantly related ({out['test']}, "
                          + ("p < 0.001" if out["p"] < 0.001 else f"p = {out['p']:.3f}") + (f", Cramér's V = {out['cramers_v']} ({out['effect']})"
                                                   if out.get("cramers_v") is not None else "") + ").")
    return out


def compare_rows(result: dict) -> pd.DataFrame:
    """A comparison flattened to one row per question and group, for Excel."""
    rows = []
    for section in ("yes_no", "numeric"):
        for r in result[section]:
            for g in r["groups"]:
                rows.append({"question_code": r["question_code"], "question": r["question"], "variable": r["variable"],
                             "group": g["level"], "n": g["n"], "yes_percent": g.get("yes_percent"),
                             "ci_low": g.get("ci_low"), "ci_high": g.get("ci_high"), "median": g.get("median"),
                             "mean": g.get("mean"), "test": r.get("test"), "p": r.get("p"), "q_bh": r.get("q"),
                             "significant_q_lt_0.05": r.get("significant"), "cramers_v": r.get("cramers_v")})
    return pd.DataFrame(rows)
