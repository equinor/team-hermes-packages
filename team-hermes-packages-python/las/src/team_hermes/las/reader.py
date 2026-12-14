import csv
import re
from collections.abc import Iterable, Iterator
from decimal import Decimal, InvalidOperation
from io import StringIO
from logging import getLogger
from typing import cast

import lasio
import polars as pl
from lasio import reader
from lasio.exceptions import LASDataError, LASHeaderError

from .constants import (
    DELIMITER_COMMA,
    DELIMITER_MAP,
    DELIMITER_SPACE,
    ENCODINGS,
    HEADER_CONTENT_TYPE,
    HEADER_FILE,
    HEADER_FILE_TYPE,
    HEADER_VERSION,
    HEADER_WELL,
    ITEM_DLM,
    ITEM_WELL,
    META_CURVES,
    META_HEADERS,
    SECTION_CURVE,
    SECTION_VERSION,
    SECTION_WELL,
)
from .errors import LasParseError
from .headers import split_header_fields, value_format
from .types import (
    LasHeaderItem,
    LasHeaderSection,
    LasSectionMeta,
    LasSections,
    LasVersionSection,
    LasWellSection,
)

logger = getLogger(__name__)

_LAS_DATA_BATCH_SIZE = 1000
_FLOAT64_INTEGER_LIMIT = 2**53


def find_header_item(section: LasHeaderSection, mnemonic: str) -> LasHeaderItem | None:
    return next((item for name, item in section.items() if name.casefold() == mnemonic.casefold()), None)


def decode_las_bytes(raw: bytes) -> str:
    """Decode raw LAS file bytes trying each supported encoding in order."""
    for encoding in ENCODINGS:
        try:
            return raw.decode("utf-8-sig" if encoding == "utf-8" else encoding)
        except UnicodeDecodeError:
            continue
    raise LasParseError("Could not decode LAS file with any supported encoding.")


def parse_file_lines_and_meta(content: str) -> tuple[list[str], list[tuple[str, int, int]]]:
    """Split a LAS file string into lines and section metadata.

    Returns:
        file_lines: all lines of the file as a list
        file_meta:  list of (section_title, start_line, end_line) tuples
                    as expected by LAS3Reader.read()
    """
    file_obj = StringIO(content)
    file_lines = content.splitlines()

    # find_sections_in_file returns (file_pos, first_line_no, last_line_no, sline)
    raw_sections = reader.find_sections_in_file(file_obj)

    # Reformat to (section_title, start_line, end_line) as LAS3Reader expects
    file_meta = [(sline, start, end) for (_pos, start, end, sline) in raw_sections]
    return file_lines, file_meta


def find_well_block(file_meta: list[tuple[str, int, int]]) -> tuple[int, int] | None:
    """Return the (start, end) line range of the ~Well section, or None."""
    for title, start, end in file_meta:
        if title.upper().startswith(SECTION_WELL):
            return start, end
    return None


def _unquote_single_value(value: str) -> str:
    if len(value) >= 2 and value.startswith('"') and value.endswith('"') and '"' not in value[1:-1]:
        return value[1:-1]
    return value


def find_well_name(file_lines: list[str], well_block: tuple[int, int] | None) -> str | None:
    """Extract the WELL mnemonic value from the ~Well section lines."""
    if not well_block:
        return None
    start, end = well_block
    for line in file_lines[start + 1 : end + 1]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("~"):
            continue
        parsed = reader.read_header_line(line)
        if parsed["name"].casefold() == ITEM_WELL.casefold():
            return _unquote_single_value(parsed["value"]) or None
    return None


def read_las(raw: bytes, file_path: str) -> tuple[list[pl.DataFrame], list[LasSectionMeta]]:
    content = decode_las_bytes(raw)
    file_lines, file_meta = parse_file_lines_and_meta(content)
    well_name = find_well_name(file_lines, find_well_block(file_meta))
    for section in file_meta:
        name, _ = _section_title(section[0])
        if name.upper() in ("V", "VERSION"):
            version = LAS3Reader(file_path, well_name).find_item_in_section(file_lines, section, "VERS")
            if version:
                try:
                    number = float(version)
                except ValueError:
                    raise LasParseError(f"Invalid LAS version: {version!r}") from None
                if 1 <= number < 3:
                    return _read_las2(content, file_lines, file_meta, file_path, well_name)
                if number != 3:
                    raise LasParseError(f"Unsupported LAS version: {version!r}")
            break
    else:
        if _has_las2_version_alias(file_lines, file_meta, LAS3Reader(file_path, well_name)):
            return _read_las2(content, file_lines, file_meta, file_path, well_name)
    return LAS3Reader(file_path=file_path, well_name=well_name).read(file_lines, file_meta)


def _has_las2_version_alias(
    file_lines: list[str], file_meta: list[tuple[str, int, int]], parser: "LAS3Reader"
) -> bool:
    for section in file_meta:
        name, _ = _section_title(section[0])
        if not name.upper().startswith("V"):
            continue
        version = parser.find_item_in_section(file_lines, section, "VERS")
        if version:
            try:
                number = float(version)
            except ValueError:
                continue
            if 1 <= number < 3:
                return True
    return False


def _iter_las2_rows(
    lines: list[str], columns: int, separator: str, *, wrapped: bool, strict_las2: bool
) -> Iterator[list[tuple[str, bool]]]:
    row_number = 0
    for line_index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            if strict_las2:
                raise LasParseError("Blank lines are not allowed in the LAS 2 data section.")
            continue
        if stripped.startswith("#"):
            if strict_las2:
                raise LasParseError("Comment lines are not allowed in the LAS 2 data section.")
            continue
        if strict_las2 and wrapped and len(line) + (2 if line_index < len(lines) - 1 else 0) > 80:
            raise LasParseError("Wrapped LAS 2 data lines must not exceed 80 characters.")
        row_number += 1
        values = _parse_las_data_row(_normalize_space_delimiters(line) if separator == " " else line, separator)
        if not wrapped and len(values) != columns:
            raise LasParseError(f"LAS 2 WRAP=NO data row {row_number} has {len(values)} values; expected {columns}.")
        if strict_las2:
            _validate_las2_numeric_values(values, separator, row_number)
        _validate_numeric_integer_precision([values], set(), row_number - 1)
        yield values


def _unwrap_las2(
    rows: Iterable[list[tuple[str, bool]]], columns: int, *, require_index_line: bool = True
) -> list[list[tuple[str, bool]]]:
    if not require_index_line:
        tokens = [token for row in rows for token in row]
        if len(tokens) % columns:
            raise LasParseError("Wrapped LAS 2 data does not match the number of curve definitions.")
        return [tokens[index : index + columns] for index in range(0, len(tokens), columns)]
    iterator = iter(rows)
    unwrapped: list[list[tuple[str, bool]]] = []
    while True:
        try:
            index_row = next(iterator)
        except StopIteration:
            return unwrapped
        if len(index_row) != 1:
            raise LasParseError("Wrapped LAS 2 index values must each be on their own line.")
        row = index_row.copy()
        while len(row) < columns:
            try:
                values = next(iterator)
            except StopIteration:
                raise LasParseError("Wrapped LAS 2 data does not match the number of curve definitions.") from None
            if len(row) + len(values) > columns:
                raise LasParseError("Wrapped LAS 2 data does not match the number of curve definitions.")
            row.extend(values)
        unwrapped.append(row)


def _validate_las2_numeric_values(values: list[tuple[str, bool]], separator: str, row_number: int) -> None:
    for column, (value, _quoted) in enumerate(values, start=1):
        if not value and separator != " ":
            continue
        if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", value):
            raise LasParseError(
                f"LAS 2 data value must be a decimal or integer; found {value!r} in column {column}, row {row_number}."
            )


def _rewrite_las2_data(
    file_lines: list[str], file_meta: list[tuple[str, int, int]], data_section: tuple[str, int, int], data: str
) -> str:
    # lasio inspects row widths using whitespace, even when DLM specifies another delimiter.
    lines = file_lines.copy()
    for title, start, end in file_meta:
        if not _section_title(title)[0].upper().startswith("V"):
            continue
        for index, line in enumerate(lines[start + 1 : end + 1], start=start + 1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            mnemonic = reader.read_header_line(line)["name"].upper()
            if mnemonic == ITEM_DLM:
                lines[index] = "DLM. SPACE : Column Data Section Delimiter"
            elif mnemonic == "WRAP":
                lines[index] = "WRAP. NO : One line per depth step"
    lines[data_section[1] + 1 : data_section[2] + 1] = [data]
    return "\n".join(lines) + "\n"


def _las2_metadata(
    file_lines: list[str], file_meta: list[tuple[str, int, int]], parser: "LAS3Reader"
) -> tuple[LasHeaderSection, LasSectionMeta]:
    sections: LasSections = {}
    version_section: LasVersionSection = {}
    well_section: LasWellSection = {}
    curves: LasHeaderSection = {}
    other: str | None = None
    for sm in file_meta:
        name, _ = _section_title(sm[0])
        section_type = name[0].upper()
        if section_type == "A":
            continue
        if section_type == "O":
            other = "\n".join(file_lines[sm[1] + 1 : sm[2] + 1])
            continue
        items = parser._parse_header_section_lines(file_lines, sm, las3=False)
        if section_type == "V":
            version_section["version"] = items
        elif section_type == "W":
            well_section["well"] = items
        elif section_type == "C":
            curves = items
        else:
            sections[name] = items
    if "version" not in version_section or "well" not in well_section or not curves:
        raise LasParseError("LAS 2 file is missing a version, well, or curve section.")
    metadata = parser.get_section_meta(version_section, well_section, curves, sections)
    if other is not None:
        metadata["headers"]["other"] = other
    return curves, metadata


def _validate_las2_section_structure(file_meta: list[tuple[str, int, int]]) -> None:
    section_types = [_section_title(title)[0][0].upper() for title, _, _ in file_meta]
    if not section_types or section_types[0] != "V":
        raise LasParseError("The first LAS 2 section must be ~V.")
    if section_types[-1] != "A":
        raise LasParseError("~A must be the last section in a LAS 2 file.")
    for section_type in "VWCPOA":
        if section_types.count(section_type) > 1:
            detail = " (LAS 2 file must contain one data section)" if section_type == "A" else ""
            raise LasParseError(f"Duplicate ~{section_type} section{detail}.")
    for section_type in "VWCA":
        if section_type not in section_types:
            raise LasParseError(f"LAS 2 file is missing required ~{section_type} section.")


def _validate_las2_header_delimiters(file_lines: list[str], file_meta: list[tuple[str, int, int]]) -> None:
    for title, start, end in file_meta:
        section_type = _section_title(title)[0][0].upper()
        if section_type not in {"V", "W", "C", "P"}:
            continue
        for line_number, line in enumerate(file_lines[start + 1 : end + 1], start=start + 2):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            dot = line.find(".")
            space = line.find(" ", dot + 1) if dot >= 0 else -1
            colon = line.rfind(":")
            mnemonic = line[:dot].strip() if dot >= 0 else ""
            units = line[dot + 1 : space] if dot >= 0 and space >= 0 else ""
            if (
                dot < 0
                or space < 0
                or colon <= space
                or not mnemonic
                or any(character.isspace() or character in ".:" for character in mnemonic)
                or any(character.isspace() or character == ":" for character in units)
            ):
                raise LasParseError(f"Invalid LAS 2 header delimiters on line {line_number}: {line!r}.")


def _validate_las2_index_rows(
    rows: Iterable[list[tuple[str, bool]]], well: LasHeaderSection, index_curve: LasHeaderItem
) -> None:
    headers = {name: find_header_item(well, name) for name in ("STRT", "STOP", "STEP", "NULL")}
    missing = [name for name, item in headers.items() if item is None]
    if missing:
        raise LasParseError(f"LAS 2 well section is missing required values: {', '.join(missing)}.")

    def decimal_value(name: str) -> Decimal:
        item = headers[name]
        if item is None:
            raise LasParseError(f"LAS 2 well section is missing required value: {name}.")
        value = item["value"]
        if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", value):
            raise LasParseError(f"LAS 2 {name} value must be a decimal or integer; found {value!r}.")
        return Decimal(value)

    start = decimal_value("STRT")
    stop = decimal_value("STOP")
    step = decimal_value("STEP")
    decimal_value("NULL")
    index_name = index_curve["mnemonic"].upper()
    if index_name in {"DEPT", "DEPTH"}:
        index_unit = index_curve["unit"].upper()
        if index_unit not in {"M", "F", "FT"}:
            raise LasParseError("LAS 2 depth index units must be M, F, or FT.")
        for name in ("STRT", "STOP", "STEP"):
            item = headers[name]
            if item is None or item["unit"].upper() != index_unit:
                raise LasParseError("LAS 2 STRT, STOP, STEP, and depth index units must match.")
    if step != 0 and any((value / step) % 1 for value in (start, stop)):
        raise LasParseError("LAS 2 STRT and STOP divided by STEP must be whole numbers.")

    previous: Decimal | None = None
    first: Decimal | None = None
    last: Decimal | None = None
    first_difference: Decimal | None = None
    consistent_step = True
    for row_number, row in enumerate(rows, start=1):
        token = row[0][0]
        if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", token):
            raise LasParseError(
                f"LAS 2 index value must be a decimal or integer; found {token!r} in row {row_number}."
            )
        value = Decimal(token)
        first = value if first is None else first
        if previous is not None:
            difference = value - previous
            if first_difference is None:
                first_difference = difference
            elif difference != first_difference:
                consistent_step = False
            if step != 0 and difference != step:
                raise LasParseError(f"LAS 2 index difference in row {row_number} does not match STEP.")
        previous = last = value
    if first is None or last is None:
        return
    if first != start:
        raise LasParseError("LAS 2 STRT must equal the first index value.")
    if last != stop:
        raise LasParseError("LAS 2 STOP must equal the last index value.")
    if consistent_step and first_difference is not None and first_difference != step:
        raise LasParseError("LAS 2 STEP must equal the consistent index difference.")


def _read_las2(
    content: str, file_lines: list[str], file_meta: list[tuple[str, int, int]], file_path: str, well_name: str | None
) -> tuple[list[pl.DataFrame], list[LasSectionMeta]]:
    try:
        data_sections = [sm for sm in file_meta if _section_title(sm[0])[0][0].upper() == "A"]
        if len(data_sections) != 1:
            raise LasParseError("LAS 2 file must contain one data section.")
        curves, metadata = _las2_metadata(file_lines, file_meta, LAS3Reader(file_path, well_name))
        version = metadata["headers"]["version"]
        version_item = find_header_item(version, "VERS")
        try:
            strict_las2 = version_item is not None and float(version_item["value"]) == 2.0
        except ValueError:
            strict_las2 = False
        if strict_las2:
            _validate_las2_section_structure(file_meta)
            _validate_las2_header_delimiters(file_lines, file_meta)
        wrap = find_header_item(version, "WRAP")
        if strict_las2 and wrap is None:
            raise LasParseError("LAS 2 version section is missing required WRAP.")
        if strict_las2 and wrap is not None and wrap["value"].upper() not in {"YES", "NO"}:
            raise LasParseError(f"Unsupported LAS 2 WRAP value: {wrap['value']!r}")
        first_curve = next(iter(curves.values()), None)
        if strict_las2 and (
            first_curve is None or first_curve["mnemonic"].upper() not in {"DEPT", "DEPTH", "TIME", "INDEX"}
        ):
            raise LasParseError("The first curve must be DEPT, DEPTH, TIME, or INDEX in a LAS 2 file.")
        dlm = find_header_item(version, ITEM_DLM)
        declared_delimiter = dlm["value"] if dlm is not None else DELIMITER_SPACE
        delimiter = declared_delimiter.upper() or DELIMITER_SPACE
        try:
            separator = DELIMITER_MAP[delimiter]
        except KeyError:
            raise LasParseError(f"Unsupported LAS delimiter: {delimiter!r}") from None
        wrapped = wrap is not None and wrap["value"].upper() == "YES"
        _, start, end = data_sections[0]
        rows = _iter_las2_rows(
            file_lines[start + 1 : end + 1], len(curves), separator, wrapped=wrapped, strict_las2=strict_las2
        )
        unwrapped: list[list[tuple[str, bool]]] = []
        if wrapped:
            unwrapped = _unwrap_las2(rows, len(curves), require_index_line=strict_las2)
            if strict_las2 and first_curve is not None:
                _validate_las2_index_rows(unwrapped, metadata["headers"]["well"], first_curve)
        elif declared_delimiter != DELIMITER_SPACE:
            unwrapped = list(rows)
            if strict_las2 and first_curve is not None:
                _validate_las2_index_rows(unwrapped, metadata["headers"]["well"], first_curve)
        else:
            if strict_las2 and first_curve is not None:
                _validate_las2_index_rows(rows, metadata["headers"]["well"], first_curve)
        if wrapped or declared_delimiter != DELIMITER_SPACE:
            null_item = find_header_item(metadata["headers"]["well"], "NULL")
            null_value = null_item["value"] if null_item is not None else "-9999"
            unwrapped = _replace_missing_delimited_values(unwrapped, separator, null_value)
            data = _serialize_las_data_rows(unwrapped, " ")
            content = _rewrite_las2_data(file_lines, file_meta, data_sections[0], data)
        # Preserve lasio's comma policy so it doesn't treat commas inside quoted fields as decimal points.
        read_policy = "comma-delimiter" if delimiter == DELIMITER_COMMA else "default"
        las = lasio.read(StringIO(content), null_policy="none", read_policy=read_policy)
        if not las.curves or las.curves[0].data is None or not len(las.curves[0].data):
            raise LasParseError("LAS file contains no data.")
        frame = pl.DataFrame([pl.Series(curve.mnemonic, curve.data.tolist(), strict=False) for curve in las.curves])
        if len(curves) != frame.width:
            raise LasParseError("LAS 2 curve definitions do not match the data columns.")
        frame.columns = list(curves)
        return [frame], [metadata]
    except (csv.Error, LASHeaderError, LASDataError, ValueError) as exc:
        if isinstance(exc, LasParseError):
            raise
        raise LasParseError(f"Could not parse LAS 2 file: {exc}") from exc


def _section_title(section_title: str) -> tuple[str, str | None]:
    match = re.match(r"\s*~?([^\s|]+)(?:\s*\|\s*~?([^\s|]+))?", section_title)
    if not match:
        raise LasParseError(f"Invalid LAS section title: {section_title!r}")
    return match.group(1), match.group(2)


def _definition_name(data_name: str) -> str:
    match = re.fullmatch(r"(.+)_Data(\[\d+\])?", data_name, re.IGNORECASE)
    return f"{match.group(1)}_Definition{match.group(2) or ''}" if match else ""


def _normalize_space_delimiters(line: str) -> str:
    if '"' not in line:
        return " ".join(line.split())
    result: list[str] = []
    quoted = False
    for character in line.strip():
        if character == '"':
            quoted = not quoted
        if character.isspace() and not quoted:
            if result and result[-1] != " ":
                result.append(" ")
        else:
            result.append(character)
    return "".join(result)


def _string_null_rows(
    rows: list[list[tuple[str, bool]]], string_columns: set[int], null_value: str
) -> dict[str, list[int]]:
    try:
        sentinel = Decimal(null_value)
    except InvalidOperation as exc:
        raise LasParseError(f"Invalid LAS NULL value: {null_value!r}") from exc
    null_rows: dict[str, list[int]] = {}
    for row_index, row in enumerate(rows):
        for column in string_columns:
            token, quoted = row[column]
            # Quoted numeric text is data, even when it matches the null sentinel.
            if quoted:
                continue
            try:
                number = Decimal(token)
            except InvalidOperation:
                continue
            matches = (
                number.is_nan() and sentinel.is_nan() if number.is_nan() or sentinel.is_nan() else number == sentinel
            )
            if matches:
                null_rows.setdefault(f"column_{column + 1}", []).append(row_index)
    return null_rows


def _quoted_las_field(line: str, start: int, separator: str) -> tuple[str, int]:
    end = start + 1
    while end < len(line):
        if line[end] != '"':
            end += 1
            continue
        if end + 1 < len(line) and line[end + 1] == '"':
            raise csv.Error("LAS data items cannot contain doubled double quotes")
        suffix = end + 1
        if separator == ",":
            while suffix < len(line) and line[suffix] in " \t":
                suffix += 1
        if suffix == len(line) or line[suffix] == separator:
            return line[start + 1 : end], suffix
        end += 1
    raise csv.Error("unterminated quoted data item")


def _las_data_field(line: str, start: int, separator: str) -> tuple[str, bool, int]:
    quote_start = start
    if separator != " ":
        while quote_start < len(line) and line[quote_start] in " \t" and line[quote_start] != separator:
            quote_start += 1
    if quote_start < len(line) and line[quote_start] == '"':
        value, end = _quoted_las_field(line, quote_start, separator)
        return value, True, end
    end = line.find(separator, start)
    if end == -1:
        end = len(line)
    return line[start:end], False, end


def _skip_spaces(line: str, position: int) -> int:
    while position < len(line) and line[position] == " ":
        position += 1
    return position


def _parse_space_delimited_row(line: str) -> list[tuple[str, bool]]:
    fields: list[tuple[str, bool]] = []
    position = _skip_spaces(line, 0)
    while position < len(line):
        value, quoted, position = _las_data_field(line, position, " ")
        fields.append((value, quoted))
        position = _skip_spaces(line, position)
    return fields


def _parse_las_data_row(line: str, separator: str) -> list[tuple[str, bool]]:
    if separator == " ":
        return _parse_space_delimited_row(line)
    fields: list[tuple[str, bool]] = []
    # Each field ends at a separator or at the end of the line; a trailing separator yields an empty field.
    position = -1
    while position < len(line):
        value, quoted, position = _las_data_field(line, position + 1, separator)
        fields.append((value, quoted))
    return fields


def _replace_missing_delimited_values(
    rows: list[list[tuple[str, bool]]], separator: str, null_value: str
) -> list[list[tuple[str, bool]]]:
    if separator == " ":
        return rows
    return [
        [(null_value, False) if value == "" and not quoted else (value, quoted) for value, quoted in row]
        for row in rows
    ]


def _iter_las_data_row_batches(
    lines: list[str], separator: str, expected_columns: int
) -> Iterable[list[list[tuple[str, bool]]]]:
    for batch_start in range(0, len(lines), _LAS_DATA_BATCH_SIZE):
        rows = [
            _parse_las_data_row(line, separator) for line in lines[batch_start : batch_start + _LAS_DATA_BATCH_SIZE]
        ]
        for row_number, row in enumerate(rows, start=batch_start + 1):
            if len(row) != expected_columns:
                raise LasParseError(
                    f"Invalid data section: {expected_columns} columns declared but {len(row)} values "
                    f"found in data row {row_number}."
                )
        yield rows


def _serialize_las_data_rows(rows: list[list[tuple[str, bool]]], separator: str) -> str:
    serialized_rows = []
    for row in rows:
        fields = []
        for value, originally_quoted in row:
            needs_quotes = (
                originally_quoted
                or '"' in value
                or separator in value
                or (separator == " " and any(character.isspace() for character in value))
            )
            escaped = value.replace('"', '""')
            fields.append(f'"{escaped}"' if needs_quotes else value)
        serialized_rows.append(separator.join(fields))
    return "\n".join(serialized_rows)


def _numeric_precision_collision_columns(rows: list[list[tuple[str, bool]]], null_value: str) -> set[int]:
    try:
        sentinel = Decimal(null_value)
        float_sentinel = float(sentinel)
    except (InvalidOperation, OverflowError, ValueError):
        return set()
    collision_columns: set[int] = set()
    for row in rows:
        for index, (value, quoted) in enumerate(row):
            if quoted:
                continue
            try:
                number = Decimal(value)
                if number.is_finite() and number != sentinel and float(number) == float_sentinel:
                    collision_columns.add(index)
            except (InvalidOperation, OverflowError, ValueError):
                continue
    return collision_columns


def _validate_numeric_integer_precision(
    rows: list[list[tuple[str, bool]]], string_columns: set[int], row_offset: int = 0
) -> None:
    for row_index, row in enumerate(rows, start=row_offset + 1):
        for column, (token, _quoted) in enumerate(row):
            if column in string_columns:
                continue
            try:
                number = Decimal(token)
            except InvalidOperation:
                continue
            if number.is_finite() and number == number.to_integral_value() and abs(number) >= _FLOAT64_INTEGER_LIMIT:
                raise LasParseError(
                    f"LAS numeric integer {token!r} in column {column + 1}, row {row_index} reaches the "
                    "safe float64 integer limit; refusing a lossy parse."
                )


def _is_string_or_datetime_format(format_spec: str) -> bool:
    format_spec = value_format(format_spec)
    if re.fullmatch(r"S\d*", format_spec, re.IGNORECASE):
        return True
    return bool(re.fullmatch(r"[DMYhms/:.\-\s]+", format_spec) and re.search(r"[DMYhms]", format_spec))


class LAS3Reader:
    def __init__(self, file_path: str, well_name: str | None) -> None:
        self.file_path = file_path
        self.well_name = well_name
        self.dlm: str = ""

    def parsing_function(self, data_section: list[str], curves: LasHeaderSection, null_value: str) -> pl.DataFrame:
        """Parses a list of LAS data lines into a polars DataFrame using the instance's delimiter setting."""
        expected_columns = len(curves)
        try:
            sep = DELIMITER_MAP[self.dlm]
        except KeyError:
            raise LasParseError(f"Unsupported LAS delimiter: {self.dlm!r}") from None
        lines = [line for line in data_section if line.strip() and not line.lstrip().startswith("#")]
        try:
            string_columns = {
                index
                for index, curve in enumerate(curves.values())
                if _is_string_or_datetime_format(curve.get("format", ""))
            }
            numeric_columns = {
                index
                for index, curve in enumerate(curves.values())
                if value_format(curve.get("format", ""))[:1].upper() in ("F", "E", "I")
            }
            for rows in _iter_las_data_row_batches(lines, sep, expected_columns):
                rows = _replace_missing_delimited_values(rows, sep, null_value)
                string_columns.update(_numeric_precision_collision_columns(rows, null_value) - numeric_columns)
                normalized = _serialize_las_data_rows(rows, sep)
                batch = pl.read_csv(
                    StringIO(normalized),
                    separator=sep,
                    quote_char='"',
                    has_header=False,
                    infer_schema_length=None,
                    schema_overrides={f"column_{index + 1}": pl.String for index in string_columns},
                )
                string_columns.update(
                    index for index in range(expected_columns) if batch.schema.get(f"column_{index + 1}") == pl.String
                )

            data_frames = []
            schema_overrides = {f"column_{index + 1}": pl.String for index in string_columns}
            for rows in _iter_las_data_row_batches(lines, sep, expected_columns):
                rows = _replace_missing_delimited_values(rows, sep, null_value)
                _validate_numeric_integer_precision(rows, string_columns)
                normalized = _serialize_las_data_rows(rows, sep)
                data = pl.read_csv(
                    StringIO(normalized),
                    separator=sep,
                    quote_char='"',
                    has_header=False,
                    infer_schema_length=None,
                    schema_overrides=schema_overrides,
                )
                if string_columns:
                    null_rows = _string_null_rows(rows, string_columns, null_value)
                    if null_rows:
                        data = data.with_columns(
                            pl.when(pl.int_range(pl.len()).is_in(row_indices))
                            .then(None)
                            .otherwise(pl.col(column))
                            .alias(column)
                            for column, row_indices in null_rows.items()
                        )
                data_frames.append(data)
            if not data_frames:
                return pl.read_csv(StringIO(""), separator=sep, quote_char='"', has_header=False)
            return pl.concat(data_frames, how="vertical_relaxed", rechunk=False)
        except (csv.Error, pl.exceptions.PolarsError) as exc:
            raise LasParseError(f"Could not parse LAS data section: {exc}") from exc

    def read(
        self, file_lines: list[str], file_meta: list[tuple[str, int, int]]
    ) -> tuple[list[pl.DataFrame], list[LasSectionMeta]]:
        """
        Reads LAS3 file.
        """
        data: list[pl.DataFrame] = []
        meta: list[LasSectionMeta] = []
        sections: LasSections = {}
        version_sect: LasVersionSection = {}
        well_sect: LasWellSection = {}

        for sm in file_meta:
            name, _ = _section_title(sm[0])
            if name.upper() in ("V", "VERSION") and version_sect:
                sections.clear()
                well_sect = {}
            if name.upper() in ("A", "ASCII") or re.fullmatch(r".+_DATA(?:\[\d+\])?", name, re.IGNORECASE):
                self._process_data_section(file_lines, sm, sections, version_sect, well_sect, data, meta)
            else:
                self._process_header_section(file_lines, sm, sections, version_sect, well_sect)

        if not meta:
            raise LasParseError("LAS file contains no data sections.")
        if "well" not in well_sect:
            raise LasParseError("LAS file is missing a ~Well section.")
        if "version" not in version_sect:
            raise LasParseError("LAS file is missing a ~Version section.")
        return data, meta

    def _process_data_section(
        self,
        file_lines: list[str],
        sm: tuple[str, int, int],
        sections: LasSections,
        version_sect: LasVersionSection,
        well_sect: LasWellSection,
        data: list[pl.DataFrame],
        meta: list[LasSectionMeta],
    ) -> None:
        try:
            file_lines[sm[1] + 1 : sm[1] + 2][0]
        except IndexError:
            raise LasParseError(f"Expected line in section {sm[0]} ({sm[1] + 1}, {sm[1] + 2})") from None
        curve_sect = self.get_curve_section(sections, sm[0])
        null_entry = find_header_item(well_sect.get("well", {}), "NULL")
        null_value = null_entry["value"] if null_entry is not None else "-9999"
        section_data = self.read_data_section_iterative(file_lines, sm, curve_sect, null_value)
        if not section_data.is_empty():
            data.append(section_data)
            meta.append(self.get_section_meta(version_sect, well_sect, curve_sect, sections))

    def _process_header_section(
        self,
        file_lines: list[str],
        sm: tuple[str, int, int],
        sections: LasSections,
        version_sect: LasVersionSection,
        well_sect: LasWellSection,
    ) -> None:
        # For nested LAS files, the last version/well section seen is preserved
        # so the nested file can still be read.
        total_items = self._parse_header_section_lines(file_lines, sm)
        if sm[0].upper().startswith(SECTION_VERSION):
            version_sect["version"] = total_items
            dlm = self.find_item_in_section(file_lines, sm, ITEM_DLM)
            self.dlm = dlm.strip().upper() if dlm else DELIMITER_SPACE
        elif sm[0].upper().startswith(SECTION_WELL):
            for item in total_items.values():
                item["value"] = _unquote_single_value(item["value"])
            well_sect["well"] = total_items
        else:
            name, _ = _section_title(sm[0])
            previous = next((key for key in sections if key.casefold() == name.casefold()), None)
            if previous is not None:
                del sections[previous]
            sections[name] = total_items

    def _parse_header_section_lines(
        self, file_lines: list[str], sm: tuple[str, int, int], *, las3: bool = True
    ) -> LasHeaderSection:
        total_items: LasHeaderSection = {}
        for line in file_lines[sm[1] + 1 : sm[2] + 1]:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("~"):
                continue
            self.add_items(total_items, self.read_header_line(line, las3=las3))
        return total_items

    def rename_duplicate(self, mnemonic: str, keys: Iterable[str], n: int = 1) -> str:
        """
        Returns new mnemonic name by appending ':N'. Example duplicate GR becomes GR:1
        """
        new_mnemonic = mnemonic + ":" + str(n)
        if new_mnemonic in keys:
            n = n + 1
            return self.rename_duplicate(mnemonic, keys, n)
        else:
            return new_mnemonic

    def add_items(self, total_items: LasHeaderSection, items: LasHeaderItem) -> None:
        """
        Adds items to dictionary, appends ':N' to duplicate mnemonics e.g. GR:1
        """
        keys = total_items.keys()
        mnemonic = items["mnemonic"]
        if mnemonic in keys:
            mnemonic = self.rename_duplicate(mnemonic, keys)
        total_items[mnemonic] = items

    def get_section_meta(
        self,
        version_sect: LasVersionSection,
        well_sect: LasWellSection,
        curve_sect: LasHeaderSection,
        section_meta: LasSections,
    ) -> LasSectionMeta:
        """
        Returns meta about one data section
        """
        headers: dict[str, str | LasHeaderSection] = {
            HEADER_FILE: self.file_path,
            HEADER_CONTENT_TYPE: "",
            HEADER_FILE_TYPE: "LAS",
            HEADER_WELL: well_sect.get("well", {}),
            HEADER_VERSION: version_sect.get("version", {}),
        }
        for key, items in section_meta.items():
            headers[key] = items

        meta = {
            META_CURVES: curve_sect,
            META_HEADERS: headers,
        }
        return cast(LasSectionMeta, meta)

    def get_curve_section(self, section_items: LasSections, data_section_name: str) -> LasHeaderSection:
        """
        Matches data with associated data information section.
        ~A is associated with ~Curve_Information, whereas
        e.g. ~LOG_DATA, ~TOP_DATA is associated with ~LOG_DEFINITION, ~TOP_DEFINITION.
        Returns mnemonics for given data_section_name
        """
        name, association = _section_title(data_section_name)
        if association is not None:
            definition_name = association
        elif name.upper() in ("A", "ASCII"):
            definition_name = SECTION_CURVE
        else:
            definition_name = _definition_name(name)
        for key, items in section_items.items():
            key_name = _section_title(key)[0].casefold()
            if key_name == definition_name.casefold() or (
                association is None and name.upper() in ("A", "ASCII") and key_name == "curve_information"
            ):
                return items
        if not definition_name:
            logger.debug(
                f"LAS3: NO MATCH DATA-MNEMONICS, section: {data_section_name}, "
                f"file: {self.file_path}, well: {self.well_name}"
            )
        return {}

    def read_header_line(self, line: str, *, las3: bool = True) -> LasHeaderItem:
        """
        Reads one section line
        """
        content, format_spec, association = split_header_fields(line) if las3 else (line, None, None)
        try:
            items = reader.read_header_line(content)
        except AttributeError as exc:
            if not las3:
                raise LasParseError(f"Could not parse LAS 2 header line: {line!r}") from exc
            raise
        header = LasHeaderItem(
            mnemonic=items["name"],
            unit=items["unit"],
            value=items["value"],
            description=re.sub(" +", " ", items["descr"]),
        )
        if format_spec is not None:
            header["format"] = format_spec
        if association is not None:
            header["association"] = association
        return header

    def find_item_in_section(self, file_lines: list[str], section_meta: tuple[str, int, int], item: str) -> str | None:
        """
        Returns an item in a section
        """
        result = None
        for line in file_lines[section_meta[1] + 1 : section_meta[2] + 1]:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("~"):
                continue
            header_line = reader.read_header_line(line)
            if header_line["name"].casefold() == item.casefold():
                result = header_line["value"]
                break
        return result

    def read_data_section_iterative(
        self,
        file_lines: list[str],
        section_meta: tuple[str, int, int],
        curves: LasHeaderSection,
        null_value: str,
    ) -> pl.DataFrame:
        """
        Returns dataframe of loaded data. Data lines are parsed based on parsing_function
        """
        data_section = file_lines[section_meta[1] + 1 : section_meta[2] + 1]
        df = self.parse_data_section(data_section, section_meta, curves, null_value)
        return df

    def parse_data_section(
        self,
        data_section: list[str],
        section_meta: tuple[str, int, int],
        curves: LasHeaderSection,
        null_value: str,
    ) -> pl.DataFrame:
        data = self.parsing_function(data_section, curves, null_value)
        self.validate_data(data, curves, section_meta)
        data.columns = list(curves)
        return data

    def validate_data(self, data: pl.DataFrame, mnemonics: Iterable[str], section_meta: tuple[str, int, int]) -> None:
        mnemonic_list = list(mnemonics)
        if data.width != len(mnemonic_list):
            raise LasParseError(
                f"Invalid data section in {section_meta[0]}: "
                f"{len(mnemonic_list)} curve mnemonics declared but {data.width} data columns found. "
                "Check that the number of curve definitions matches the number of data columns."
            )
