from collections import Counter

from tokenizer import tokenize


def top_words(text, n):
    """Return the n most frequent words as (word, count) tuples."""
    counts = Counter(tokenize(text))
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:n]
