"""Limited post-processing of the Korean output, based on the English input.

1. Game term fixes only for rules that fired in `glossary.preprocess`.
2. Repeated output is collapsed ONLY when the source does not repeat itself.
3. Short, impolite-free game callouts get casual endings. Polite or long sentences are untouched.
"""
import re

from gamelingua.translation.glossary import _POST, fix_particles, has_game_signal

_FILLER = re.compile(r"^(?:\W*blah\W*)+$", re.IGNORECASE)  # "Blah blah." -> model gives nonsense
_POLITE = re.compile(r"(?i)\b(?:please|sir|ma'am|thank\w*|sorry|excuse|would you|could you|may i|hello|hi)\b")
_MAX_CALLOUT_WORDS = 8

# sentence-final polite endings -> casual (only inside a short game callout)
_CASUAL = [
    (re.compile(r"하지 마세요(?=[.!?]?$)"), "하지 마"),
    (re.compile(r"하세요(?=[.!?]?$)"), "해"),
    (re.compile(r"해요(?=[.!?]?$)"), "해"),
    (re.compile(r"합니다(?=[.!?]?$)"), "해"),
    (re.compile(r"(있|없|했|였|됐|갔|왔|봤)습니다(?=[.!?]?$)"), r"\1어"),
    (re.compile(r"입니다(?=[.!?]?$)"), "이야"),
]


def _words(text: str) -> list:
    return re.findall(r"[\w']+", text.lower())


def _source_repeats(source: str) -> bool:
    """True if the English itself repeats a word or a 2-3 word phrase back to back."""
    w = _words(source)
    for n in (1, 2, 3):
        for i in range(len(w) - 2 * n + 1):
            if w[i:i + n] == w[i + n:i + 2 * n]:
                return True
    # the same clause said twice ("One shot. One shot.", "Go A, then go B, go A")
    clauses = [" ".join(_words(c)) for c in re.split(r"[,.!?;]", source)]
    clauses = [c for c in clauses if c]
    return len(clauses) != len(set(clauses))


def _longest_source_run(source: str) -> int:
    """Longest run of the same English word in a row ("go go go" -> 3)."""
    best = run = 1
    w = _words(source)
    for a, b in zip(w, w[1:]):
        run = run + 1 if a == b else 1
        best = max(best, run)
    return best


def cap_word_runs(text: str, limit: int) -> str:
    """A word repeated more often than the source repeats it is cut down to `limit` copies."""
    return re.sub(r"(\S+)(?:[\s,]+\1){%d,}" % limit, lambda m: " ".join([m.group(1)] * limit), text)


def collapse_repeats(text: str) -> str:
    """Keep one copy of a word/phrase repeated 3+ times (or a 2-4 word phrase repeated 2+ times)."""
    # Only copies separated by spaces count: "A에서 한 적, A에서 한 적" (comma list) may be real information.
    text = re.sub(r"([^\s,.!?;]+)(?:\s+\1){2,}", r"\1", text)
    text = re.sub(r"((?:[^\s,.!?;]+\s+){1,3}[^\s,.!?;]+)(?:\s+\1)+", r"\1", text)
    # same sentence twice in a row
    parts = re.split(r"(?<=[.!?])\s+", text)
    dedup = [p for i, p in enumerate(parts) if i == 0 or p != parts[i - 1]]
    return " ".join(dedup)


def postprocess(korean: str, source: str, tags: set, game_mode: bool = True) -> str:
    if _FILLER.match(source.strip()):
        return "어쩌고저쩌고"
    result = korean
    if game_mode:
        for tag in tags:
            for pattern, replacement in _POST.get(tag, ()):
                result = pattern.sub(replacement, result)
                if re.search(r"[가-힣]", replacement):
                    result = fix_particles(result, replacement)
    if _source_repeats(source):
        result = cap_word_runs(result, max(3, _longest_source_run(source) + 1))  # only runaway repetition
    else:
        result = collapse_repeats(result)
    if game_mode and len(_words(source)) <= _MAX_CALLOUT_WORDS and not _POLITE.search(source) \
            and has_game_signal(source):
        for pattern, replacement in _CASUAL:
            result = pattern.sub(replacement, result)
    return result
