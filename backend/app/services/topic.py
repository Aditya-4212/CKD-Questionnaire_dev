"""Topic label for questions: UACR-specific, or about chronic kidney disease in general."""
import re

# What makes a question UACR-specific rather than about CKD in general.
_UACR = re.compile(r"\buacr\b|\bacr\b|albumin|albuminuria|urine (?:test|protein|sample)|protein in (?:the )?urine"
                   r"|dipstick|urine (?:for|albumin)", re.IGNORECASE)


def focus(*texts: str) -> str:
    """'UACR' if the question or its quote is about urine albumin testing, else 'CKD'."""
    return "UACR" if any(_UACR.search(t or "") for t in texts) else "CKD"
