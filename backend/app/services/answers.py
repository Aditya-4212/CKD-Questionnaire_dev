"""Response types: how each is configured and which answers are valid. Used by every route that saves answers."""

RESPONSE_TYPES = ("yes_no", "number", "single_choice", "scale")
DEFAULT_SCALE = ["Strongly disagree", "Disagree", "Neutral", "Agree", "Strongly agree"]


def clean_options(response_type: str, options: list[str] | None) -> list[str]:
    """Validate and tidy the options for a question. Raises ValueError with a readable message."""
    opts = [str(o).strip() for o in (options or []) if str(o).strip()]
    if response_type in ("yes_no", "number"):
        return []
    if len({o.lower() for o in opts}) != len(opts):
        raise ValueError("Answer options must be different from each other")
    if any(len(o) > 120 for o in opts):
        raise ValueError("Each answer option must be 120 characters or fewer")
    if response_type == "single_choice" and not 2 <= len(opts) <= 12:
        raise ValueError("A multiple-choice question needs 2 to 12 answer options")
    if response_type == "scale" and not 3 <= len(opts) <= 10:
        raise ValueError("A rating scale needs 3 to 10 labelled points (e.g. 5 from 'Strongly disagree' to 'Strongly agree')")
    return opts


def valid(q: dict, value: str) -> bool:
    """Is this stored answer value allowed for this (published) question?"""
    if (value == "dont_know" and q.get("allow_dont_know")) or (value == "na" and q.get("allow_na")):
        return True
    kind = q.get("response_type", "yes_no")
    if kind == "yes_no":
        return value in ("yes", "no")
    if kind in ("single_choice", "scale"):
        # Answers store the 1-based position of the chosen option, e.g. "2".
        return value.isdigit() and 1 <= int(value) <= len(q.get("options") or [])
    try:
        return 0 <= float(value) <= 1_000_000_000 and len(value) <= 20
    except ValueError:
        return False


def label(q: dict, value: str) -> str:
    """Readable answer text for exports, e.g. '2' -> 'Disagree'."""
    names = {"yes": "Yes", "no": "No", "dont_know": "Don't know", "na": "Not applicable"}
    if value in names:
        return names[value]
    if q.get("response_type") in ("single_choice", "scale") and value.isdigit():
        opts = q.get("options") or []
        i = int(value)
        if 1 <= i <= len(opts):
            return f"{i} – {opts[i - 1]}" if q["response_type"] == "scale" else opts[i - 1]
    return value
