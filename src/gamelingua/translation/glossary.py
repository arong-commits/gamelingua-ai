"""Context-aware game term handling (Valorant), applied BEFORE and AFTER translation.

General translation models read "spike" or "ult" literally. Ambiguous words are rewritten
only when the sentence itself carries a game signal ("plant", "enemies", "B site", agent names...).
Without a signal the sentence is left alone, so "the spike in the graph" stays normal English.

Each rule that fires leaves a tag. The post-processing step only fixes Korean words that belong
to a rule that actually fired (e.g. "폭탄" -> "스파이크" only if the source said "spike").
Safety net: if a rewrite loses a number, a site letter or a negation, the original text is used.
"""
import re
from dataclasses import dataclass, field

_END = r"(?=\s*(?:[.,!?]|$))"  # the phrase ends here

# Agent names the model garbles ("Jett" -> "트"). Written in Hangul, the model copies them as they are.
_AGENTS = {"Jett": "제트", "Reyna": "레이나", "Sova": "소바", "Cypher": "사이퍼", "Killjoy": "킬조이",
           "Raze": "레이즈", "Yoru": "요루"}
_AGENT_RE = re.compile(r"\b(" + "|".join(_AGENTS) + r")\b")

# ---- game signals: any one of these marks the sentence as game talk -------------------------
_SIGNALS = [re.compile(p) for p in (
    r"(?i)\b(?:defus\w*|ults?|ulti|one[- ]shot|vandal|phantom|sheriff|eco round|force[- ]?buy)\b",
    r"\b[ABC] (?:(?i:site|main|short|long|link|heaven|hell|lobby|garden|market))\b",  # A site, B main
    r"\b(?i:rush|hit|push|go|take) [ABC]\b(?!['a-z])",                                    # rush B (letter is upper case)
    r"(?i)\bspike\b[^.!?]*\b(?:down|planted|dropped|carrier|defus\w*)\b",
    r"(?i)\b(?:peek|hold(?:ing)?)\b[^.!?]*\b(?:mid|heaven|hell|main|short|long)\b",
    r"\b(?:" + "|".join(_AGENTS) + r")\b",
)]


# Weak signals are also ordinary English ("enemies", "rifle"); they allow mild rewrites only.
_WEAK_SIGNAL = re.compile(r"(?i)\b(?:enem(?:y|ies)|flank\w*|rifles?)\b")


def has_strong_signal(text: str) -> bool:
    return any(p.search(text) for p in _SIGNALS)


def has_game_signal(text: str) -> bool:
    return has_strong_signal(text) or bool(_WEAK_SIGNAL.search(text))


# ---- rules: (tag, pattern, replacement, needs_signal) -----------------------------------------
# Order matters: longer phrases first.
_RULES = [(tag, re.compile(p), r, needs) for tag, p, r, needs in (
    ("spike", r"(?i:\b(?:the )?spike(?:'s| is)? down)" + _END, "the bomb has been dropped", "strong"),
    ("spike", r"(?i:\bspike\b)", "bomb", "strong"),
    ("save", r"(?i:\bsave (your|the|my) (?:weapon|gun))\b", r"keep \1 gun", False),
    ("save", r"(?i:\bsave (this|next|the next) round)\b", r"skip buying \1 round", True),
    ("rotate", r"(?i:\brotate to)\b", "move to", True),
    ("rush", r"(?i:\brush) ([ABC])" + _END, r"attack \1 quickly", True),
    ("site", r"\b([ABC]) (?i:site)\b", r"area \1", True),
    ("peek", r"(?i:\bpeek(?:ing)?\b)(?= (?:the|mid|heaven|hell|main|short|long|[ABC]\b))", "look at", "strong"),
    ("peek", r"(?i:\bpeek(?:ing)?\b)", "look", "strong"),
    ("mid", r"(?i:(?:\bthe )?\bmid\b(?!-))", "the middle", True),
    ("heaven", r"(?i:(?:\bthe )?\bheaven\b)", "the upper floor", "strong"),
    ("low", r"\b(?i:(he|she|it|one|(?:the )?enemy|(?:the )?player|(?:the )?guy))(?: is|'s) low\b(?! (?:on|hp|health|ammo))",
     r"\1 has little health left", True),
    ("low", r"\b(?i:(they|we|you|enemies))(?: are|'re) low\b(?! (?:on|hp|health|ammo))", r"\1 have little health left", True),
    ("low", r"\b(?i:i)(?: am|'m) low\b(?! (?:on|hp|health|ammo))", "I have little health left", True),
    ("ult", r"(?i:\bult(?:i)?s\b)", "ultimate abilities", False),
    ("ult", r"(?i:\bult(?:i)?\b)", "ultimate ability", False),
    ("comms", r"(?i:\bcomms\b)", "voice chat", True),
)]

# Korean fixes, applied only when the tag fired. (tag -> [(pattern, replacement)])
_POST = {
    "spike": [(re.compile("폭탄"), "스파이크")],
    "ult": [(re.compile(r"(?:궁극|최고|최상)(?:적인|의)?\s*(?:능력|기술|스킬)(?:들)?"), "궁극기")],
    "low": [(re.compile(r"건강(?: 상태)?"), "체력")],
}

# What a rewrite must keep: digits, number words, site letters, negations.
_KEEP = re.compile(
    r"\b(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten|[ABC]|not|no|never|none|"
    r"\w+n't|don't|can't|won't|next|last|tomorrow|yesterday|later|again|before|after)\b", re.IGNORECASE)
_SITE_LETTER = re.compile(r"\b[ABC]\b")


def _kept_tokens(text: str) -> list:
    out = []
    for m in _KEEP.finditer(text):
        word = m.group(0)
        if len(word) == 1 and word.isalpha():
            # a single "a"/"A" is an article unless it is an upper-case site letter
            if not (word.isupper() and _SITE_LETTER.fullmatch(word)):
                continue
        out.append(word.lower() if len(word) > 1 else word)
    return sorted(out)


@dataclass
class Prepared:
    text: str                                  # English text sent to the model
    tags: set = field(default_factory=set)     # rules that fired


def preprocess(text: str, game_mode: bool = True, protect_names: bool = True) -> Prepared:
    """protect_names: write agent names in Hangul. Good for NLLB; OPUS-MT drops such names, so pass False."""
    if not game_mode:
        return Prepared(text)
    signal, strong = has_game_signal(text), has_strong_signal(text)
    result, tags = text, set()
    for tag, pattern, replacement, needs_signal in _RULES:
        if (needs_signal and not signal) or (needs_signal == "strong" and not strong):
            continue
        new = pattern.sub(replacement, result)
        if new != result:
            tags.add(tag)
            result = new
    if signal and protect_names:
        new = _AGENT_RE.sub(lambda m: _AGENTS[m.group(1)], result)
        if new != result:
            tags.add("agent")
            result = new
    if result == text:
        return Prepared(text)
    if _kept_tokens(result) != _kept_tokens(text):  # a number, site letter or negation was lost
        return Prepared(text)
    if "spike" in tags and re.search(r"(?i)\bbomb\b", text):  # source already said "bomb"
        tags.discard("spike")
    return Prepared(result[:1].upper() + result[1:], tags)


def apply_glossary(text: str) -> str:
    """English-only rewrite (kept for callers that do not need the tags)."""
    return preprocess(text).text


_PARTICLES = {"은": ("은", "는"), "는": ("은", "는"), "이": ("이", "가"), "가": ("이", "가"),
              "을": ("을", "를"), "를": ("을", "를")}


def fix_particles(text: str, term: str) -> str:
    """After inserting `term`, pick the particle (은/는, 이/가, 을/를) that matches its last syllable."""
    has_final = (ord(term[-1]) - 0xAC00) % 28 != 0
    def pick(m):
        return _PARTICLES[m.group(1)][0 if has_final else 1]
    return re.sub(re.escape(term) + r"(은|는|이|가|을|를)(?![가-힣])",
                  lambda m: term + pick(m), text)
