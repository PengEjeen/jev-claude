import re


def slugify(text):
    """Return a URL slug for text."""
    # Classify the original characters first: lowercasing can turn non-ASCII letters
    # into ASCII ones (U+212A KELVIN SIGN -> "k", U+0130 -> "i" + combining dot).
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
