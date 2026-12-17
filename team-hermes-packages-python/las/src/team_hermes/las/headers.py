import re

import polars as pl

from .errors import LasParseError

_HEADER_FIELDS = re.compile(r'"(?:[^"]|"")*"|\{(?P<format>[^{}]*)\}|\|(?P<association>.*)')
# LAS 3 date (upper case) and time (lower case) parts, longest first.
_DATE_PARTS = {
    "YYYY": "%Y",
    "MMMM": "%B",
    "MMM": "%b",
    "MM": "%m",
    "M": "%-m",
    "DD": "%d",
    "D": "%-d",
    "hh": "%H",
    "mm": "%M",
    "ss": "%S",
}
_DATE_TOKENS = re.compile("|".join(_DATE_PARTS) + r"|[-/:. ]")


def strftime_format(format_spec: str) -> str | None:
    """Translate a LAS date/time format such as DD/MM/YYYY hh:mm, or return None for other formats."""
    parts = _DATE_TOKENS.findall(format_spec)
    if "".join(parts) != format_spec or not _DATE_PARTS.keys() & set(parts):
        return None
    return "".join(_DATE_PARTS.get(part, part) for part in parts)


def parse_dates(text: pl.Series, fmt: str, pattern: str, *, error: type[ValueError]) -> pl.Series:
    dtype = pl.Datetime if any(part in fmt for part in "hms") else pl.Date
    try:
        dates = text.str.strptime(dtype, pattern, strict=False)
    except pl.exceptions.ComputeError as exc:
        raise error(f"Invalid date format {{{fmt}}} in LAS column {text.name!r}.") from exc
    # Polars accepts shorter fields, even two digits for YYYY. Check the spelling, not the case of month names.
    formatted = dates.dt.to_string(pattern)
    invalid = text.filter(formatted.str.to_lowercase().ne_missing(text.str.to_lowercase()))
    if len(invalid):
        raise error(f"Invalid value {invalid[0]!r} for format {{{fmt}}} in LAS column {text.name!r}.")
    return dates


def value_format(format_spec: str) -> str:
    """Extract an array element's format without changing its spacing metadata."""
    if format_spec[:1].upper() == "A":
        return format_spec[1:].split(";", 1)[0] or "F"
    return format_spec


def split_header_fields(text: str) -> tuple[str, str | None, str | None]:
    """Separate LAS 3 format and association suffixes, excluding quoted text."""
    content_end = len(text)
    format_spec = None
    association = None
    for match in _HEADER_FIELDS.finditer(text):
        if match.group("format") is not None:
            if format_spec is not None:
                raise LasParseError(f"Multiple LAS format fields: {text!r}")
            format_spec = match.group("format").strip()
            content_end = match.start()
            suffix = text[match.end() :].strip()
            if not format_spec or (suffix and not suffix.startswith("|")):
                raise LasParseError(f"Invalid LAS format field: {text!r}")
        elif match.group("association") is not None:
            association = match.group("association").strip()
            content_end = min(content_end, match.start())
            if not association:
                raise LasParseError(f"Empty LAS association field: {text!r}")
            break
    return text[:content_end].rstrip(), format_spec, association
