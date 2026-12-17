import re

from .errors import LasParseError

_HEADER_FIELDS = re.compile(r'"(?:[^"]|"")*"|\{(?P<format>[^{}]*)\}|\|(?P<association>.*)')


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
