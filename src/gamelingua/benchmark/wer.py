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


def align_words(reference: str, hypothesis: str) -> list:
    """Minimum-edit alignment: [(op, ref_word|None, hyp_word|None)], op in equal/sub/del/ins."""
    ref, hyp = normalize_words(reference), normalize_words(hypothesis)
    n, m = len(ref), len(hyp)
    cost = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        cost[i][0] = i
    for j in range(m + 1):
        cost[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost[i][j] = min(cost[i - 1][j] + 1, cost[i][j - 1] + 1,
                             cost[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]))
    ops, i, j = [], n, m
    while i or j:  # walk back; fixed tie order (match/sub, then deletion, then insertion)
        if i and j and cost[i][j] == cost[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            ops.append(("equal" if ref[i - 1] == hyp[j - 1] else "sub", ref[i - 1], hyp[j - 1]))
            i, j = i - 1, j - 1
        elif i and cost[i][j] == cost[i - 1][j] + 1:
            ops.append(("del", ref[i - 1], None))
            i -= 1
        else:
            ops.append(("ins", None, hyp[j - 1]))
            j -= 1
    return ops[::-1]


def edge_errors(reference: str, hypothesis: str) -> dict:
    """Operation on the first and last reference word (insertions at the edges are ignored)."""
    ref_ops = [op for op, _, _ in align_words(reference, hypothesis) if op != "ins"]
    return {"first": ref_ops[0] if ref_ops else None, "last": ref_ops[-1] if ref_ops else None}
