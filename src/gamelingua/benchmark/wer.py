"""Word error rate (WER) = (substitutions + deletions + insertions) / reference words.

Case and punctuation are ignored. Numbers are NOT converted ("2" and "two" count as an error).
"""
import re


def normalize_words(text: str) -> list:
    return re.findall(r"[a-z0-9']+", text.lower().replace("’", "'"))


def word_errors(reference: str, hypothesis: str):
    """Return (edit distance in words, number of reference words)."""
    ref, hyp = normalize_words(reference), normalize_words(hypothesis)
    # Levenshtein distance, keeping only the previous row of the table.
    row = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        previous, row[0] = row[0], i
        for j, h in enumerate(hyp, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (r != h))
    return row[-1], len(ref)
