"""Russian typography rules, artifact cleaning, and strict Typst escaping."""

from __future__ import annotations

import re
from typing import List

NBSP = "\u00A0"

# Short Russian prepositions, conjunctions, and particles that should not dangle at line end
_SHORT_WORDS = (
    "в|к|с|о|у|и|а|я|не|ни|но|на|за|по|из|до|от|об|ко|со|во|же|бы|ли|да|ну|то|же"
)

_RE_DASH_MID = re.compile(r"[ \t]+[–—]")
_RE_HYPHEN_AS_DASH = re.compile(r"(?<=\S)[ \t]+-[ \t]+(?=\S)")
_RE_DIALOGUE_DASH = re.compile(r"^([ \t]*)[-–—][ \t]+")
_RE_SHORT_WORD = re.compile(
    rf"(^|[\s«(„\"—\[])({_SHORT_WORDS})[ \t]+(?=\S)",
    flags=re.IGNORECASE,
)
_RE_ABBR_TD = re.compile(r"\b(т)\.[ \t]*(д|п|е)\.", flags=re.IGNORECASE)
_RE_ITD = re.compile(r"\b(и)[ \t]+(т\.\u00A0(?:д|п)\.)", flags=re.IGNORECASE)
_RE_NUM_UNIT = re.compile(
    r"(\d)[ \t]+(с\.|стр\.|г\.|гг\.|в\.|вв\.|%|₽|руб\.|мм|см|м|км|кг|г|млн|млрд|тыс\.|№)(?=$|[\s,.;:!?)\"»])",
    flags=re.IGNORECASE,
)
_RE_NO_NUM = re.compile(r"(№|§)[ \t]+(\d)")
_RE_INITIALS = re.compile(r"\b([А-ЯЁA-Z]\.)[ \t]+([А-ЯЁA-Z]\.)[ \t]+([А-ЯЁA-Z][а-яёa-z]+)")
_RE_SINGLE_INITIAL = re.compile(r"\b([А-ЯЁ]\.)[ \t]+([А-ЯЁ][а-яё]{2,})")
_RE_ELLIPSIS = re.compile(r"(?<!\.)\.\.\.(?!\.)")

# Typst markup characters that must be escaped inside [...] content blocks
_TYPST_CONTENT_SPECIAL = re.compile(r"([\\#$@*_\[\]<>`~])")
# Leading Typst list/heading markers if they begin a raw paragraph
_RE_LEADING_MARKUP = re.compile(r"^([ \t]*)([=+\-/])(?=[ \t])")

# Typical OCR/FB2/PDF junk artifact lines
_RE_ARTIFACT_LINE = re.compile(
    r"^\s*(?:[–—\-_•·*]+|\[\d{1,4}\]|\(\d{1,4}\)|стр\.\s*\d+|\d{1,4})\s*$",
    flags=re.IGNORECASE,
)


def apply_smart_quotes(text: str) -> str:
    """Convert straight double quotes to Russian guillemets «...» with basic nesting."""
    if '"' not in text:
        return text

    out: List[str] = []
    depth = 0
    n = len(text)
    for i, ch in enumerate(text):
        if ch != '"':
            out.append(ch)
            continue

        prev_ch = text[i - 1] if i > 0 else ""
        next_ch = text[i + 1] if i + 1 < n else ""

        # Decide opening vs closing quote
        is_open = (
            i == 0
            or prev_ch in " \t\n\r\u00A0([{—–-/"
            or (depth == 0 and next_ch not in " \t\n\r\u00A0.,;:!?)]}—–-")
        )
        if is_open and next_ch and next_ch not in " \t\n\r\u00A0":
            if depth == 0:
                out.append("«")
            else:
                out.append("„")
            depth += 1
        else:
            if depth > 1:
                out.append("“")
                depth -= 1
            elif depth == 1:
                out.append("»")
                depth = 0
            else:
                out.append("»")
    return "".join(out)


def apply_russian_typography(
    text: str,
    *,
    smart_quotes: bool = True,
    is_line_start: bool = True,
) -> str:
    """Apply Russian typographic rules to a raw text node (never Typst markup).

    Uses lambda replacements everywhere to avoid Python 3.12 re.error on \\u escapes.
    """
    if not text:
        return text

    result = text

    if smart_quotes:
        result = apply_smart_quotes(result)

    # Ellipsis ... -> …
    result = _RE_ELLIPSIS.sub(lambda _m: "…", result)

    # Dialogue dash at line start: "- Привет" -> "—\u00A0Привет"
    if is_line_start:
        result = _RE_DIALOGUE_DASH.sub(lambda m: f"{m.group(1)}—{NBSP}", result)

    # Spaced hyphen as em-dash: "слово - слово" -> "слово\u00A0— слово"
    result = _RE_HYPHEN_AS_DASH.sub(lambda _m: f"{NBSP}— ", result)

    # Non-breaking space before en/em-dash in mid-phrase
    result = _RE_DASH_MID.sub(lambda _m: f"{NBSP}—", result)

    # Non-breaking spaces in т. д., т. п., т. е.
    result = _RE_ABBR_TD.sub(lambda m: f"{m.group(1)}.{NBSP}{m.group(2)}.", result)
    result = _RE_ITD.sub(lambda m: f"{m.group(1)}{NBSP}{m.group(2)}", result)

    # Numbers with units / abbreviations and № / §
    result = _RE_NUM_UNIT.sub(lambda m: f"{m.group(1)}{NBSP}{m.group(2)}", result)
    result = _RE_NO_NUM.sub(lambda m: f"{m.group(1)}{NBSP}{m.group(2)}", result)

    # Russian initials: А. С. Пушкин -> А.\u00A0С.\u00A0Пушкин
    result = _RE_INITIALS.sub(
        lambda m: f"{m.group(1)}{NBSP}{m.group(2)}{NBSP}{m.group(3)}",
        result,
    )
    result = _RE_SINGLE_INITIAL.sub(lambda m: f"{m.group(1)}{NBSP}{m.group(2)}", result)

    # Short prepositions/conjunctions — run twice to catch pairs like "и в доме"
    for _ in range(2):
        result = _RE_SHORT_WORD.sub(
            lambda m: f"{m.group(1)}{m.group(2)}{NBSP}",
            result,
        )

    return result


def escape_content(text: str) -> str:
    """Escape raw text for Typst markup content blocks `[...]`.

    Escapes all Typst markup specials AND comment sequences (`//`, `/*`) so URLs
    and bibliographic references like `// Пер. с англ.` never break compilation.
    """
    if not text:
        return ""

    # Normalize Windows/old-Mac newlines
    s = text.replace("\r\n", "\n").replace("\r", "\n")

    # 1. Escape Typst markup special characters (including backslash first via single pass)
    s = _TYPST_CONTENT_SPECIAL.sub(lambda m: "\\" + m.group(1), s)

    # 2. Escape comment openers: // -> \/\/ and /* -> \/\*
    # Note: `*` was already escaped to `\*`, so `/*` became `/\*` — escape `/` before `\*` too
    s = s.replace("//", r"\/\/")
    s = s.replace(r"/\*", r"\/\*")

    # 3. Escape leading list/heading markers on each line
    lines = s.split("\n")
    escaped_lines = [
        _RE_LEADING_MARKUP.sub(lambda m: f"{m.group(1)}\\{m.group(2)}", line)
        for line in lines
    ]
    return "\n".join(escaped_lines)


def escape_str(text: str) -> str:
    """Escape raw text for Typst double-quoted string literals `"..."`.

    Escapes ONLY backslash, double quote, and control line breaks.
    """
    if not text:
        return ""
    s = text.replace("\\", "\\\\").replace('"', '\\"')
    s = s.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    return s


def is_artifact_line(text: str) -> bool:
    """Return True if a standalone paragraph looks like a dangling junk artifact."""
    stripped = text.strip()
    if not stripped:
        return True
    if len(stripped) <= 12 and _RE_ARTIFACT_LINE.match(stripped):
        return True
    return False


def deduplicate_bibliography_lines(lines: List[str]) -> List[str]:
    """Remove exact duplicate entries in bibliography while preserving order."""
    seen = set()
    result = []
    for line in lines:
        key = re.sub(r"\s+", " ", line.strip()).lower()
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(line)
    return result
