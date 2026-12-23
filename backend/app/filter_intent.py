"""Recognize one-condition questions about uploaded datasets."""

import re
from dataclasses import dataclass
from typing import Literal

from .dataset_import import DatasetColumn


FilterIntent = Literal["list", "count"]
RECORDS = r"(?:records|people|rows)"
WHERE_FILTER = re.compile(
    rf"(?P<verb>show|list|count)\s+(?:{RECORDS}|customers)\s+where\s+", re.IGNORECASE,
)
HOW_MANY_FILTER = re.compile(
    rf"how\s+many\s+{RECORDS}\s+have\s+", re.IGNORECASE,
)
FILTER_REQUEST = re.compile(
    rf"\b(?:where|whose|having)\b|^filter\b|\bset\s+to\b|"
    rf"\b(?:{RECORDS}|customers)\s+(?:if|with|(?:that\s+)?have)\b",
    re.IGNORECASE,
)
LOCATION_QUESTION_START = re.compile(
    r"^(?:(?:(?:can|could|would)\s+you\s+)?(?:show|tell)\s+me\s+)?where\b\s*",
    re.IGNORECASE,
)
# Leave the following whitespace available for an adjacent delimiter.
IS_SEPARATOR = re.compile(r"\s+is(?=\s)", re.IGNORECASE)
SET_TO_SEPARATOR = re.compile(r"\s+set\s+to(?=\s)", re.IGNORECASE)
UNSUPPORTED_VALUE_START = re.compile(
    r"^(?:[<>=!≥≤]|(?:not|above|below|over|under|between|before|after|"
    r"at\s+(?:least|most)|no\s+(?:more|less)\s+than|(?:greater|less|more|fewer)[\s‐‑-]+than|equal\s+to|"
    r"(?:starts?|ends?)\s+with|contains?)\b)",
    re.IGNORECASE,
)
NUMBER_SCALE = r"(?:hundred|thousand|million|billion)"
NUMBER_WORD = (
    r"(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|"
    rf"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|{NUMBER_SCALE})"
)
APPROXIMATE_NUMBER = re.compile(
    rf"^(?:approximately|approx\.?|around|about)\s+(?:[+-]?\s*(?:\d|\.\d)|"
    rf"(?:{NUMBER_WORD}|a\s+{NUMBER_SCALE})\b)",
    re.IGNORECASE,
)
TIME_UNIT = r"(?:years?|months?|days?|hours?|minutes?|seconds?)"
UNSUPPORTED_NUMBER_SUFFIX = re.compile(
    r"^[+-]?(?:\d+(?:\.\d+)?|\.\d+)"
    rf"(?:\s*\+(?=$|[\s)\]}}.!,;:?]|{TIME_UNIT}\b)"
    rf"|\s+(?:{TIME_UNIT}\s+)?(?:plus|or\s+(?:more|less)|minimum|maximum|at\s+(?:least|most))\b)",
    re.IGNORECASE,
)
# Match recognizable clauses, not isolated words in dataset labels. A bare
# "limit 10" needs a clause marker to distinguish it from "Speed Limit 10".
ROW_COUNT = rf"(?:\d+|{NUMBER_WORD}(?:[\s-]+{NUMBER_WORD})*)"
ROW_UNIT = rf"(?:{RECORDS}|results?)"
UNSUPPORTED_VALUE_CLAUSE = re.compile(
    rf"""
    \b(?:(?:sort(?:ed)?|order(?:ed)?|group)\s+by\s+\S
        |sort(?:ed)?\s+alphabetically\b)
    |[\s,;:(]+(?:ascending|descending)\b(?:\s*[)\]]?\s*$|\s+(?:by|order)\b|[,;])
    |[\s,;:(]+(?:newest|oldest)\s+first\s*[)\]]?\s*$
    |[\s,;:(]+first\s+{ROW_COUNT}\b(?:\s+{ROW_UNIT}\b)?\s*[)\]]?\s*$
    |\s+limit\s+(?:to\s+{ROW_COUNT}\b|{ROW_COUNT}\s+{ROW_UNIT}\b)
    |(?:[.!?;,:(\[–—]\s*(?:then\s+)?|\s+then\s+)
        (?:
            (?:show|list|take)\s+(?:only\s+|(?:the\s+)?first\s+)?{ROW_COUNT}\b
            |limit\s+(?:to\s+)?{ROW_COUNT}\b
            |(?:page|skip|offset)\s+{ROW_COUNT}\b
            |(?:next|previous)\s+page\b
            |in\s+alphabetical\s+order\b
            |sort(?:ed)?\s+(?:a\s+to\s+z|z\s+to\s+a)\b
            |(?:show|list|count)\s+(?:all\s+)?{ROW_UNIT}\b
            |filter\s+(?:by|where)\b
        )
    """,
    re.IGNORECASE | re.VERBOSE,
)
CONNECTOR = re.compile(r"\s+(?:and|or)\s+", re.IGNORECASE)
HEADER_SEPARATORS = re.compile(r"[\s_-]+")
QUOTED_HEADER = re.compile(r'"((?:[^"]|"")*)"')
QUOTE_PAIRS = {'"': '"', "'": "'", "‘": "’", "“": "”"}
BARE_QUOTE = re.compile(r"""["“”‘]|(?<!\w)['’]|['’](?!\w)""")
DOTTED_INITIALS = re.compile(r"(?:\b[^\W\d_]\.){2,}$")


@dataclass(frozen=True)
class FilterResolution:
    status: Literal["supported", "ambiguous_column", "unsupported"]
    intent: FilterIntent | None = None
    column: DatasetColumn | None = None
    value: str | None = None
    candidates: tuple[str, ...] = ()
    reason: Literal["unsupported_question", "unknown_column"] | None = None
    choices: tuple[tuple[DatasetColumn, str], ...] = ()


def looks_like_filter(question: str) -> bool:
    """Identify explicit filter wording that should stay on the local path."""
    # An opening "where" asks for a location. Still check for later filter clauses.
    body = LOCATION_QUESTION_START.sub("", question.strip(), count=1)
    return FILTER_REQUEST.search(body) is not None


def _literal_value(text: str) -> str | None:
    text = text.strip()
    if not text:
        return None
    closing_quote = QUOTE_PAIRS.get(text[0])
    if closing_quote:
        opening = re.escape(text[0])
        closing = re.escape(closing_quote)
        content = rf"[^{closing}]|{closing}{closing}"
        if closing_quote in ("'", "’"):
            content += rf"|(?<=\w){closing}(?=\w)"
        match = re.fullmatch(rf"{opening}((?:{content})*){closing}\s*[.!?]?", text)
        if match and match[1]:
            return match[1].replace(closing_quote * 2, closing_quote)
        return None

    # Bare values keep internal punctuation and dotted initials such as D.C.
    # Quote a value to preserve other terminal punctuation or surrounding spaces.
    if text.endswith(("?", "!")) or (text.endswith(".") and not DOTTED_INITIALS.search(text)):
        text = text[:-1].rstrip()
    # Ignore opening punctuation and Unicode whitespace only for detection.
    comparison = re.sub(r"^[\s([{,:;]+", "", text)
    if (
        not text or BARE_QUOTE.search(text)
        or UNSUPPORTED_VALUE_START.match(comparison) or UNSUPPORTED_VALUE_CLAUSE.search(text)
        or APPROXIMATE_NUMBER.match(comparison) or UNSUPPORTED_NUMBER_SUFFIX.match(comparison)
        or CONNECTOR.search(text)
    ):
        return None
    return text


def _matching_columns(header: str, columns: tuple[DatasetColumn, ...]) -> tuple[DatasetColumn, ...]:
    exact = tuple(column for column in columns if column.label.strip() == header)
    if exact:
        return exact
    folded = header.casefold()
    case_matches = tuple(column for column in columns if column.label.strip().casefold() == folded)
    if case_matches:
        return case_matches
    normalized = HEADER_SEPARATORS.sub(" ", folded)
    return tuple(
        column for column in columns
        if HEADER_SEPARATORS.sub(" ", column.label.strip().casefold()) == normalized
    )


def resolve_filter(question: str, columns: tuple[DatasetColumn, ...]) -> FilterResolution:
    """Resolve a single filter without creating SQL.

    Double-quote a header to mark its boundaries. Double any internal double
    quotes, for example: Show records where "Company ""Short"" Name" is HQ.
    Straight or curly quotes around a value preserve its spaces and punctuation.
    A straight apostrophe or right curly single quote between word characters
    is part of the value. Otherwise, use matching outer quotes or double an
    embedded closing quote inside a quoted value.
    """
    if len(question) > 500 or "\n" in question or "\r" in question:
        return FilterResolution("unsupported", reason="unsupported_question")

    question = question.strip()
    match = WHERE_FILTER.match(question)
    if match:
        intent: FilterIntent = "count" if match["verb"].casefold() == "count" else "list"
        separator = IS_SEPARATOR
    else:
        match = HOW_MANY_FILTER.match(question)
        intent = "count"
        separator = SET_TO_SEPARATOR
    if not match:
        return FilterResolution("unsupported", reason="unsupported_question")

    condition = question[match.end():]
    interpretations: list[tuple[DatasetColumn, str]] = []
    matched_header = False
    unknown_value = None
    for delimiter in separator.finditer(condition):
        header = condition[:delimiter.start()].strip()
        if '"' in header:
            quoted = QUOTED_HEADER.fullmatch(header)
            if not quoted:
                continue
            header = quoted[1].replace('""', '"').strip()
        if not header:
            continue

        matches = _matching_columns(header, columns)
        matched_header = matched_header or bool(matches)
        value_text = condition[delimiter.end():].lstrip()
        value = _literal_value(value_text)
        if value is not None:
            if matches:
                interpretations.extend((column, value) for column in matches)
            else:
                unknown_value = value
        if matches and value_text.startswith(tuple(QUOTE_PAIRS)):
            # Separators inside an explicitly quoted value are literal text.
            break

    if len(interpretations) == 1:
        column, value = interpretations[0]
        return FilterResolution("supported", intent, column=column, value=value)
    if interpretations:
        candidates = tuple(dict.fromkeys(column.label for column, _ in interpretations))
        values = {value for _, value in interpretations}
        return FilterResolution(
            "ambiguous_column", intent, value=values.pop() if len(values) == 1 else None,
            candidates=candidates, choices=tuple(interpretations),
        )
    if not matched_header and unknown_value is not None:
        return FilterResolution("unsupported", intent, value=unknown_value, reason="unknown_column")
    return FilterResolution("unsupported", reason="unsupported_question")
