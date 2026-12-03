"""Valorant jargon -> plain English, applied BEFORE translation.

General translation models read "spike" or "rush B" literally. Rewriting the English first
works with any backend. Site letters (A/B/C) are matched in upper case only, so that the
article "a" is not mistaken for a site.
"""
import re

_END = r"(?=\s*(?:[.,!?]|$))"  # the phrase ends here

# Order matters: longer phrases first.
_RULES = [(re.compile(pattern), replacement) for pattern, replacement in (
    (r"(?i:\bspike(?:'s| is)? down)" + _END, "the bomb has been dropped"),
    (r"(?i:\bspike\b)", "bomb"),
    (r"(?i:\bsave (your|the|my) (?:weapon|gun))\b", r"keep \1 gun"),
    (r"(?i:\brotate to)\b", "move to"),
    (r"(?i:\brush) ([ABC])" + _END, r"attack \1 quickly"),
    (r"\b([ABC]) (?i:site)\b", r"area \1"),
    (r"(?i:\bpeek)\b", "look at"),
    (r"(?i:(?:\bthe )?\bmid\b(?!-))", "the middle"),
    (r"(?i:(?:\bthe )?\bheaven\b)", "the upper floor"),
)]


def apply_glossary(text: str) -> str:
    result = text
    for pattern, replacement in _RULES:
        result = pattern.sub(replacement, result)
    if result != text:
        result = result[:1].upper() + result[1:]
    return result
