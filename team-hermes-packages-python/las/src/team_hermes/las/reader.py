import re
from collections.abc import Iterable, Iterator
from itertools import batched, chain
from typing import cast

import polars as pl

from .constants import DELIMITERS
from .errors import LasParseError
from .headers import split_header_fields, value_format
from .types import LasHeaderItem, LasHeaderSection, LasMetaHeaders, LasSectionMeta


def find_header_item(section: LasHeaderSection, mnemonic: str) -> LasHeaderItem | None:
    return next((item for name, item in section.items() if name.casefold() == mnemonic.casefold()), None)


def _value(section: LasHeaderSection, mnemonic: str, default: str) -> str:
    item = find_header_item(section, mnemonic)
    return item["value"] if item else default


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def _sections(content: str) -> Iterator[tuple[str, list[str]]]:
    title = ""
    lines: list[str] = []
    for line in content.splitlines():
        if line.lstrip(" ").startswith("~"):
            if title:
                yield title, lines
            title = line.lstrip(" ")[1:].strip()
            if not title:
                raise LasParseError("Empty LAS section title.")
            lines = []
        else:
            lines.append(line)
    if title:
        yield title, lines


def _content_lines(lines: Iterable[str]) -> Iterator[str]:
    return (line for line in lines if line.strip() and not line.lstrip().startswith("#"))


def _unquote(value: str) -> str:
    return value[1:-1] if value.startswith('"') and value.endswith('"') else value


def _headers(lines: list[str], *, las3: bool) -> LasHeaderSection:
    items: LasHeaderSection = {}
    for line in _content_lines(lines):
        body, fmt, association = split_header_fields(line) if las3 else (line, None, None)
        fields, colon, description = body.rpartition(":")
        name, dot, rest = (fields if colon else body).partition(".")
        name = name.strip()
        if not dot or not name:
            raise LasParseError(f"Could not parse LAS {'3' if las3 else '2'} header line: {line!r}")
        unit, *value = re.split(r"\s+", rest, maxsplit=1)
        item = LasHeaderItem(
            mnemonic=name,
            unit=unit,
            value=value[0].strip() if value else "",
            description=description.strip() if colon else "",
        )
        if fmt is not None:
            item["format"] = fmt
        if association is not None:
            item["association"] = association
        key = name
        n = 1
        while key in items:
            key = f"{name}:{n}"
            n += 1
        items[key] = item
    return items


def _las2_frame(lines: list[str], curves: LasHeaderSection, wrap: str) -> pl.DataFrame:
    if wrap not in ("YES", "NO"):
        raise LasParseError(f"Unsupported LAS 2 WRAP value: {wrap!r}")
    physical = (line.split() for line in _content_lines(lines))
    width = len(curves)
    rows = batched(chain.from_iterable(physical), width) if wrap == "YES" else physical
    columns: list[list[float]] = [[] for _ in curves]
    for n, row in enumerate(rows, 1):
        if len(row) != width:
            raise LasParseError(f"LAS 2 WRAP={wrap} data row {n} has {len(row)} values; expected {width}.")
        for column, token in zip(columns, row, strict=True):
            try:
                column.append(float(token))
            except ValueError:
                raise LasParseError(f"Invalid LAS 2 number {token!r} in data row {n}.") from None
    if not columns[0]:
        raise LasParseError("LAS file contains no data.")
    return pl.DataFrame(dict(zip(curves, columns, strict=True)))


def _las3_fields(line: str, separator: str, field_pattern: re.Pattern[str]) -> list[str]:
    if '"' not in line:
        return line.split() if separator == " " else [token.strip() for token in line.split(separator)]
    # Keep the outer quotes: in a text column "-9999" is text, but -9999 can be NULL.
    line = (line.strip() if separator == " " else line) + separator
    fields = []
    pos = 0
    while pos < len(line):
        field = field_pattern.match(line, pos)
        if not field:
            raise LasParseError(f"Invalid quoted LAS data field: {line[pos:]!r}")
        fields.append(field[1].strip())
        pos = field.end()
    return fields


def _las3_column(name: str, curve: LasHeaderItem, fields: list[str], null: str) -> pl.Series:
    fmt = value_format(curve.get("format", "")).upper()
    numeric = fmt.startswith(("F", "E", "I"))
    if numeric or not fmt:
        values = pl.Series(name, [_unquote(field).strip() if field else null for field in fields], dtype=pl.String)
        for dtype in (pl.Int64, pl.Float64):
            numbers = values.cast(dtype, strict=False)
            if not numbers.has_nulls():
                return numbers
        if numeric:
            raise LasParseError(f"Invalid numeric data in LAS column {name!r} (format {fmt}).")
    try:
        sentinel = float(null)
    except ValueError:
        raise LasParseError(f"Invalid LAS NULL value: {null!r}") from None
    # Only unquoted numeric tokens can be missing-value markers in a text column.
    numeric_tokens = pl.Series(fields, dtype=pl.String).cast(pl.Float64, strict=False)
    text = [
        None if not token or number == sentinel else _unquote(token)
        for token, number in zip(fields, numeric_tokens, strict=True)
    ]
    return pl.Series(name, text, dtype=pl.String)


def _las3_frame(lines: list[str], curves: LasHeaderSection, separator: str, null: str) -> pl.DataFrame:
    # Each match consumes one field and its delimiter, including an empty final field for COMMA/TAB.
    pattern = (
        re.compile(r'("[^"]*"|[^\s"]\S*)\s+')
        if separator == " "
        else re.compile(rf' *("[^"]*"|(?!")[^{separator}]*) *{separator}')
    )
    columns: list[list[str]] = [[] for _ in curves]
    for n, line in enumerate(lines, 1):
        # A tab-only line is a row of missing fields when TAB is the delimiter.
        if not line.strip(" " if separator == "\t" else None) or line.lstrip(" ").startswith("#"):
            continue
        row = _las3_fields(line, separator, pattern)
        if len(row) != len(curves):
            raise LasParseError(
                f"Invalid data section: {len(curves)} columns declared but {len(row)} values in row {n}."
            )
        for column, token in zip(columns, row, strict=True):
            column.append(token)
    if not columns[0]:
        raise LasParseError("LAS file contains no data.")
    return pl.DataFrame(
        [
            _las3_column(name, curve, fields, null)
            for (name, curve), fields in zip(curves.items(), columns, strict=True)
        ]
    )


def _metadata(
    path: str,
    version: LasHeaderSection,
    well: LasHeaderSection,
    curves: LasHeaderSection,
    extra: dict[str, LasHeaderSection | str],
) -> LasSectionMeta:
    headers = dict(extra, file=path, content_type="", file_type="LAS", version=version, well=well)
    return {"curves": curves, "headers": cast(LasMetaHeaders, headers)}


def _read_las2(
    sections: Iterator[tuple[str, list[str]]], version: LasHeaderSection, path: str
) -> tuple[list[pl.DataFrame], list[LasSectionMeta]]:
    data: list[str] | None = None
    well: LasHeaderSection | None = None
    curves: LasHeaderSection = {}
    extra: dict[str, LasHeaderSection | str] = {}
    for title, lines in sections:
        match title[0].upper():
            case "A":
                if data is not None:
                    raise LasParseError("LAS 2 file must contain one data section.")
                data = lines
            case "W":
                well = _headers(lines, las3=False)
            case "C":
                curves = _headers(lines, las3=False)
            case "P":
                extra[title.split()[0]] = _headers(lines, las3=False)
            case "O":
                extra["other"] = "\n".join(lines)
            case "V":
                raise LasParseError("Multiple LAS files are not supported.")
            case _:
                extra[title.split()[0]] = "\n".join(lines)
    if data is None or well is None or not curves:
        raise LasParseError("LAS 2 file is missing a well, curve, or data section.")
    frame = _las2_frame(data, curves, _value(version, "WRAP", "NO").upper())
    return [frame], [_metadata(path, version, well, curves, extra)]


def _read_las3(
    sections: Iterator[tuple[str, list[str]]], version: LasHeaderSection, path: str
) -> tuple[list[pl.DataFrame], list[LasSectionMeta]]:
    dlm = _value(version, "DLM", "SPACE").upper() or "SPACE"
    if dlm not in DELIMITERS:
        raise LasParseError(f"Unsupported LAS delimiter: {dlm!r}")
    if _value(version, "WRAP", "NO").upper() != "NO":
        raise LasParseError("LAS 3 only supports WRAP=NO.")

    frames: list[pl.DataFrame] = []
    metadata: list[LasSectionMeta] = []
    extra: dict[str, LasHeaderSection | str] = {}
    definitions: dict[str, LasHeaderSection] = {}
    well: LasHeaderSection | None = None
    for title, lines in sections:
        section_name, _, association = title.partition("|")
        if not section_name.strip():
            raise LasParseError(f"Invalid LAS section title: {title!r}")
        name = section_name.split()[0]
        key = name.casefold()
        if key == "version":
            raise LasParseError("Multiple LAS files are not supported.")
        if key == "well":
            well = _headers(lines, las3=True)
            for item in well.values():
                item["value"] = _unquote(item["value"])
        elif key in ("a", "ascii") or re.fullmatch(r".+_data(?:\[\d+\])?", key):
            if well is None:
                raise LasParseError("LAS file is missing a well section before the data.")
            if key in ("ascii", "a"):
                definition = "curve"
            else:
                definition = re.sub(r"_data(?=\[|$)", "_definition", key)
            if association.strip():
                definition = association.strip().lstrip("~").casefold()
            curves = definitions.get(definition)
            if not curves:
                raise LasParseError(f"No curve definitions for ~{name} (expected ~{definition}).")
            frames.append(_las3_frame(lines, curves, DELIMITERS[dlm], _value(well, "NULL", "-9999")))
            metadata.append(_metadata(path, version, well, curves, extra))
        else:
            items = _headers(lines, las3=True)
            extra[name] = items
            if key in ("curve", "curve_information") or re.fullmatch(r".+_definition(?:\[\d+\])?", key):
                definitions["curve" if key == "curve_information" else key] = items
    if not frames:
        raise LasParseError("LAS file contains no data sections.")
    return frames, metadata


def read_las(raw: bytes, file_path: str) -> tuple[list[pl.DataFrame], list[LasSectionMeta]]:
    """Read the data sections and their metadata, without certifying LAS conformance."""
    sections = _sections(_decode(raw))
    title, lines = next(sections, ("", []))
    if not title.upper().startswith("V"):
        raise LasParseError("LAS file must begin with a version section.")
    for line in _content_lines(lines):
        match = re.match(r"\s*VERS\s*\.\s*([^\s:]+)", line, re.I)
        if match:
            break
    else:
        raise LasParseError("LAS version section is missing VERS.")
    try:
        version = float(match[1])
    except ValueError:
        raise LasParseError(f"Invalid LAS version: {match[1]!r}") from None
    if version == 3:
        return _read_las3(sections, _headers(lines, las3=True), file_path)
    if 1 <= version < 3:
        return _read_las2(sections, _headers(lines, las3=False), file_path)
    raise LasParseError(f"Unsupported LAS version: {match[1]!r}")
