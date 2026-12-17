import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from io import StringIO
from itertools import pairwise
from numbers import Real
from typing import Literal

import polars as pl

from .constants import DELIMITERS
from .errors import LasParseError, LasWriteError
from .headers import parse_dates, split_header_fields, strftime_format, value_format
from .types import HeaderInput

_INDEX_DESCRIPTIONS = {"STRT": "START DEPTH", "STOP": "STOP DEPTH", "STEP": "STEP", "NULL": "NULL VALUE"}
# Standard ~Well lines, written with an empty value when missing.
_WELL_DESCRIPTIONS = {
    "COMP": "COMPANY",
    "WELL": "WELL",
    "FLD": "FIELD",
    "LOC": "LOCATION",
    "PROV": "PROVINCE",
    "CNTY": "COUNTY",
    "STAT": "STATE",
    "CTRY": "COUNTRY",
    "SRVC": "SERVICE COMPANY",
    "DATE": "DATE",
    "UWI": "UNIQUE WELL ID",
    "API": "API NUMBER",
}
# Formats for date and time columns without one; DD/MM/YYYY is the LAS 3 default.
_DATE_FORMATS: dict[type[pl.DataType], str] = {
    pl.Date: "DD/MM/YYYY",
    pl.Datetime: "DD/MM/YYYY hh:mm:ss",
    pl.Time: "hh:mm:ss",
}


@dataclass(frozen=True)
class _Item:
    mnemonic: str
    unit: str = ""
    value: str = ""
    description: str = ""
    format: str = ""
    association: str = ""


def _items(section: HeaderInput | None) -> dict[str, _Item]:
    """Read header items keyed by name, as the reader returns them; the mnemonic defaults to the key."""
    items = {}
    for name, item in (section or {}).items():
        fields = {key: "" if value is None else str(value) for key, value in item.items()}
        fields.setdefault("mnemonic", name)
        try:
            items[name] = _Item(**fields)
        except TypeError as exc:
            raise LasWriteError(f"Invalid LAS header {name}: {exc}") from exc
    return items


def _decimal(value: object) -> Decimal:
    try:
        return Decimal(str(value))
    except InvalidOperation:
        raise LasWriteError(f"Invalid numeric LAS value: {value!r}") from None


def _fixed(number: Decimal) -> str:
    text = format(number, "f")
    return text if "." in text else text + ".0"


def _index_headers(values: Iterable[object], *, log: bool, null: Decimal) -> dict[str, str]:
    try:
        index = [_decimal(value) for value in values]
    except LasWriteError:
        if log:
            raise LasWriteError("LAS log index must be numeric.") from None
        # A core table may start with a sample name rather than a depth.
        index = []
    if not all(value.is_finite() and value != null for value in index):
        if log:
            raise LasWriteError("LAS log index must contain finite, non-NULL values.")
        index = []
    steps = [b - a for a, b in pairwise(index)]
    if log and steps and not (all(step > 0 for step in steps) or all(step < 0 for step in steps)):
        raise LasWriteError("LAS log index must be continuously increasing or decreasing.")
    step = steps[0] if steps and all(s == steps[0] for s in steps) else Decimal(0)
    return {
        "STRT": _fixed(index[0] if index else null),
        "STOP": _fixed(index[-1] if index else null),
        "STEP": _fixed(step),
    }


def _check_las2_index(curve: _Item, headers: dict[str, str]) -> None:
    mnemonic = curve.mnemonic
    if mnemonic.upper() not in ("DEPT", "DEPTH", "TIME", "INDEX"):
        raise LasWriteError(f"LAS 2 index curve must be DEPT, DEPTH, TIME, or INDEX, not {mnemonic!r}.")
    if mnemonic.upper() in ("DEPT", "DEPTH") and curve.unit.upper() not in ("M", "F", "FT"):
        raise LasWriteError(f"LAS 2 depth index unit must be M, F, or FT, not {curve.unit!r}.")
    step = Decimal(headers["STEP"])
    if step and any(Decimal(headers[name]) % step for name in ("STRT", "STOP")):
        raise LasWriteError(f"LAS 2 STRT and STOP must be whole multiples of STEP {headers['STEP']}.")


def _check_las2_characters(text: str) -> None:
    character = re.search(r"[^\x20-\x7e\r\n]", text)
    if character:
        line = text.count("\n", 0, character.start()) + 1
        raise LasWriteError(f"LAS 2 allows only printable ASCII; line {line} contains {character[0]!r}.")


def _single_line(text: str, label: str) -> str:
    if text and text.splitlines() != [text]:
        raise LasWriteError(f"{label} cannot contain line breaks.")
    return text


def _header_value(item: _Item, separator: str, *, parameter: bool = False) -> str:
    value = item.value
    label = f"LAS {'parameter' if parameter else 'well header'} {item.mnemonic}"
    _single_line(value, label)
    if value.startswith('"') and value.endswith('"'):
        return value
    if '"' in value:
        raise LasWriteError(f"{label} contains unsupported double quotes.")
    if separator not in value and not any(c in value for c in "{}|") and value == value.strip():
        return value
    if parameter:
        if value_format(item.format).upper().startswith(("F", "I", "E")):
            return value
        if not item.format:
            # Unformatted numeric intervals are already delimited; scalar text needs quoting.
            parts = value.split() if separator == " " else value.split(separator)
            if parts and all(re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", part.strip()) for part in parts):
                return value
    return f'"{value}"'


def _writable_format(fmt: str, mnemonic: str) -> str:
    element = value_format(fmt)
    if element.upper() not in ("F", "I", "E", "S") and not strftime_format(element):
        raise LasWriteError(f"Unsupported LAS writing format {{{fmt}}} on {mnemonic}; use an unsized format.")
    return element.upper()


def _check_field(mnemonic: str, field: str, text: str, forbidden: str, *, whitespace: bool = False) -> None:
    character = next((c for c in text if c in forbidden or (whitespace and c.isspace())), None)
    if character is not None:
        raise LasWriteError(f"LAS header {mnemonic} {field} cannot contain {character!r}: {text!r}.")


def _header_line(item: _Item, value: str, *, las3: bool) -> str:
    """Format a header line, rejecting fields that the LAS delimiters would split differently."""
    mnemonic, unit, description = item.mnemonic, item.unit, item.description
    reserved = "{}|" if las3 else ""
    if not mnemonic or mnemonic[0] in "#~":
        raise LasWriteError(f"LAS header mnemonic {mnemonic!r} must be nonempty and cannot start with '#' or '~'.")
    _check_field(mnemonic, "mnemonic", mnemonic, ".:" + reserved, whitespace=True)
    _check_field(mnemonic, "unit", unit, ":" + reserved, whitespace=True)
    quoted = len(value) > 1 and value[0] == value[-1] == '"' and '"' not in value[1:-1]
    if not quoted:
        _check_field(mnemonic, "value", value, reserved)
    _check_field(mnemonic, "description", description, ":" + reserved)
    fmt = item.format if las3 else ""
    association = item.association.strip() if las3 else ""
    if fmt:
        _writable_format(fmt, mnemonic)
    suffix = [f"{{{fmt}}}" if fmt else "", f"| {association}" if association else ""]
    prefix = f"{mnemonic}.{unit} {value} : "
    text = " ".join(part for part in [description, *suffix] if part)
    line = _single_line(prefix + text, f"LAS header {mnemonic}").rstrip()
    # A quote in the unit can pair with a value's opening quote and expose a literal | or {format}.
    if las3 and '"' in prefix:
        try:
            fields = split_header_fields(line)
        except LasParseError:
            fields = None
        if fields != ((prefix + description).rstrip(), fmt or None, association or None):
            raise LasWriteError(f"LAS header {mnemonic} contains ambiguous double quotes.")
    return line + "\n"


def _well_lines(well: list[_Item], index: dict[str, str], unit: str, *, las3: bool, separator: str) -> list[str]:
    given = {item.mnemonic.upper(): item for item in well}
    lines = [
        _header_line(_Item(name, "" if name == "NULL" else unit, value, _INDEX_DESCRIPTIONS[name]), value, las3=las3)
        for name, value in index.items()
    ]
    for item in well:
        if item.mnemonic.upper() not in index:
            lines.append(_header_line(item, _header_value(item, separator) if las3 else item.value, las3=las3))
    missing = dict(_WELL_DESCRIPTIONS)
    if las3:
        if not {"X", "Y", "HZCS", "GDAT"} <= given.keys():
            missing |= {"LATI": "LATITUDE", "LONG": "LONGITUDE", "GDAT": "GEODETIC DATUM"}
        country = given.get("CTRY")
        if country and country.value.strip().lower() == "ca":
            missing["LIC"] = "LICENSE NUMBER"
    lines.extend(
        _header_line(_Item(name, description=description), "", las3=las3)
        for name, description in missing.items()
        if name not in given
    )
    return lines


def _default_format(dtype: pl.DataType) -> str:
    if dtype.is_integer():
        return "I"
    if dtype.is_numeric() or dtype == pl.Null:
        return "F"
    return _DATE_FORMATS.get(dtype.base_type(), "S")


def _date_text(column: pl.Series, fmt: str, pattern: str) -> pl.Series:
    has_date = any(part in fmt for part in "DMY")
    has_time = any(part in fmt for part in "hms")
    if column.dtype == pl.Null:
        return column
    if (
        column.dtype == pl.Datetime
        or (column.dtype == pl.Date and not has_time)
        or (column.dtype == pl.Time and not has_date)
    ):
        column = column.dt.to_string(pattern)
    elif column.dtype != pl.String:
        raise LasWriteError(f"Cannot write {column.dtype} as {{{fmt}}} in LAS column {column.name!r}.")
    if has_date:
        parse_dates(column.replace("", None), fmt, pattern, error=LasWriteError)
    return column


def _data_value(value: object, fmt: str, null: Decimal, separator: str) -> str:
    if value is None or value == "":
        return _fixed(null)
    if fmt in ("F", "E", "I") or isinstance(value, Real | Decimal):
        number = _decimal(value)
        if number.is_nan() or number == null:
            return _fixed(null)
        if not number.is_finite():
            raise LasWriteError(f"Invalid numeric LAS value: {value!r}")
        if fmt == "I":
            if number != number.to_integral_value():
                raise LasWriteError(f"Non-integer LAS value for I: {value!r}")
            if not -(2**63) <= number < 2**63:
                raise LasWriteError(f"LAS integer outside the Int64 range: {value!r}")
            return str(int(number))
        if fmt == "E":
            return format(number, "E")
        if fmt == "F":
            return _fixed(number)
    text = _single_line(str(value), "LAS string")
    if '"' in text:
        if text.startswith('"') or '""' in text or separator in text:
            raise LasWriteError("LAS string cannot be represented with the selected delimiter and embedded quotes.")
        return text
    return f'"{text}"'


def write_las_to_stream(
    data: pl.DataFrame,
    *,
    null_value: float,
    curves: HeaderInput | None = None,
    well: HeaderInput | None = None,
    version_headers: HeaderInput | None = None,
    parameters: HeaderInput | None = None,
    other: str = "",
    delimiter: Literal["SPACE", "COMMA", "TAB"] = "SPACE",
    dataset_type: Literal["log", "core"] = "log",
    version: Literal["2.0", "3.0"] = "3.0",
) -> StringIO:
    """Write one unwrapped Log or Core data set with a curve for each DataFrame column."""
    if version not in ("2.0", "3.0") or dataset_type not in ("log", "core") or delimiter not in DELIMITERS:
        raise LasWriteError(
            f"Unsupported LAS version, dataset type, or delimiter: {version}, {dataset_type}, {delimiter}"
        )
    las3 = version == "3.0"
    core = dataset_type == "core"
    if core and not las3:
        raise LasWriteError("LAS 2 cannot represent a LAS 3 Core data set.")
    if las3 and other.strip():
        raise LasWriteError("LAS 3 cannot represent nonempty ~Other content.")
    null = _decimal(null_value)
    if not null.is_finite():
        raise LasWriteError("The null value must be finite.")
    if data.is_empty():
        raise LasWriteError("LAS data must contain at least one row.")
    curve_items = _items(curves)
    items = [curve_items.get(name) or _Item(name) for name in data.columns]
    index = _index_headers(data.to_series(0).to_list(), log=not core, null=null) | {"NULL": _fixed(null)}
    if not las3:
        _check_las2_index(items[0], index)

    separator = DELIMITERS[delimiter] if las3 else " "
    stream = StringIO(newline="\n" if las3 else "\r\n")
    stream.write(f"~Version\nVERS. {version} : LAS version\nWRAP. NO : One line per sample\n")
    if las3:
        stream.write(f"DLM. {delimiter} : Column delimiter\n")
    for item in _items(version_headers).values():
        if item.mnemonic.upper() not in {"VERS", "WRAP", "DLM"}:
            stream.write(_header_line(item, item.value, las3=las3))
    stream.write("~Well\n")
    stream.writelines(_well_lines(list(_items(well).values()), index, items[0].unit, las3=las3, separator=separator))
    parameter_section = "~Core_Parameter\n" if core else "~Parameter\n"
    parameter_lines = [
        _header_line(item, _header_value(item, separator, parameter=True) if las3 else item.value, las3=las3)
        for item in _items(parameters).values()
    ]
    if las3:
        stream.write(parameter_section)
        stream.writelines(parameter_lines)
    stream.write("~Core_Definition\n" if core else "~Curve\n")
    columns = []
    formats = []
    for item, column in zip(items, data.get_columns(), strict=True):
        if las3:
            item = replace(item, format=item.format or _default_format(column.dtype))
            fmt = value_format(item.format)
            pattern = strftime_format(fmt)
            if pattern:
                column = _date_text(column, fmt, pattern)
        stream.write(_header_line(item, item.value, las3=las3))
        formats.append(_writable_format(item.format, item.mnemonic) if las3 else "F")
        columns.append(column.to_list())
    if not las3:
        stream.write(parameter_section)
        stream.writelines(parameter_lines)
        stream.write("~Other\n")
        for line in StringIO(other, newline=None):
            if line.lstrip().startswith("~"):
                raise LasWriteError("LAS 2 ~Other lines cannot start with '~'.")
            stream.write(line.rstrip("\n") + "\n")
    stream.write("~Core_Data | Core_Definition\n" if core else "~ASCII\n")
    for row in zip(*columns, strict=True):
        stream.write(
            separator.join(_data_value(v, fmt, null, separator) for v, fmt in zip(row, formats, strict=True)) + "\n"
        )
    if not las3:
        _check_las2_characters(stream.getvalue())
    stream.seek(0)
    return stream
