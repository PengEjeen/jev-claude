import re


def tokenize(text):
    """Return the lowercase words of text, in order."""
    # Classify the original characters first: lowercasing can turn non-ASCII letters
    # into ASCII ones (U+212A KELVIN SIGN -> "k", U+0130 -> "i" + combining dot).
    return [w.lower() for w in re.findall(r"[A-Za-z0-9']+", text)]
