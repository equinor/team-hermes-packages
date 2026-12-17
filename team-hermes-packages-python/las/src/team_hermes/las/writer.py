import re
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation
from io import StringIO
from itertools import pairwise
from numbers import Real
from typing import Literal

import lasio

from .constants import DELIMITERS
from .headers import split_header_fields, value_format


def _decimal(value: object) -> Decimal:
    try:
        return Decimal(str(value))
    except InvalidOperation:
        raise ValueError(f"Invalid numeric LAS value: {value!r}") from None


def _fixed(number: Decimal) -> str:
    text = format(number, "f")
    return text if "." in text else text + ".0"


def _index_headers(values: Iterable[object], *, log: bool, null: Decimal) -> dict[str, str]:
    try:
        index = [_decimal(value) for value in values]
    except ValueError:
        if log:
            raise ValueError("LAS log index must be numeric.") from None
        # A core table may start with a sample name rather than a depth.
        index = []
    if not all(value.is_finite() and value != null for value in index):
        if log:
            raise ValueError("LAS log index must contain finite, non-NULL values.")
        index = []
    steps = [b - a for a, b in pairwise(index)]
    if log and steps and not (all(step > 0 for step in steps) or all(step < 0 for step in steps)):
        raise ValueError("LAS log index must be continuously increasing or decreasing.")
    step = steps[0] if steps and all(s == steps[0] for s in steps) else Decimal(0)
    return {
        "STRT": _fixed(index[0] if index else null),
        "STOP": _fixed(index[-1] if index else null),
        "STEP": _fixed(step),
    }


def _check_las2_index(curve: lasio.CurveItem, headers: dict[str, str]) -> None:
    mnemonic = str(curve.original_mnemonic)
    if mnemonic.upper() not in ("DEPT", "DEPTH", "TIME", "INDEX"):
        raise ValueError(f"LAS 2 index curve must be DEPT, DEPTH, TIME, or INDEX, not {mnemonic!r}.")
    if mnemonic.upper() in ("DEPT", "DEPTH") and str(curve.unit).upper() not in ("M", "F", "FT"):
        raise ValueError(f"LAS 2 depth index unit must be M, F, or FT, not {curve.unit!r}.")
    step = Decimal(headers["STEP"])
    if step and any(Decimal(headers[name]) % step for name in ("STRT", "STOP")):
        raise ValueError(f"LAS 2 STRT and STOP must be whole multiples of STEP {headers['STEP']}.")


def _check_las2_characters(text: str) -> None:
    character = re.search(r"[^\x20-\x7e\r\n]", text)
    if character:
        line = text.count("\n", 0, character.start()) + 1
        raise ValueError(f"LAS 2 allows only printable ASCII; line {line} contains {character[0]!r}.")


def _single_line(text: str, label: str) -> str:
    if text and text.splitlines() != [text]:
        raise ValueError(f"{label} cannot contain line breaks.")
    return text


def _header_value(item: lasio.HeaderItem, separator: str, *, parameter: bool = False) -> str:
    value = str(item.value) if item.value is not None else ""
    label = f"LAS {'parameter' if parameter else 'well header'} {item.mnemonic}"
    _single_line(value, label)
    if value.startswith('"') and value.endswith('"'):
        return value
    if '"' in value:
        raise ValueError(f"{label} contains unsupported double quotes.")
    if separator not in value and not any(c in value for c in "{}|") and value == value.strip():
        return value
    if parameter:
        _, fmt, _ = split_header_fields(item.descr)
        if value_format(fmt or "").upper().startswith(("F", "I", "E")):
            return value
        if not fmt:
            # Unformatted numeric intervals are already delimited; scalar text needs quoting.
            parts = value.split() if separator == " " else value.split(separator)
            if parts and all(re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", part.strip()) for part in parts):
                return value
    return f'"{value}"'


def _writable_format(fmt: str, mnemonic: str) -> str:
    element = value_format(fmt)
    if element.upper() not in ("F", "I", "E", "S") and not re.fullmatch(r"[DMYhms/:.\- ]+", element):
        raise ValueError(f"Unsupported LAS writing format {{{fmt}}} on {mnemonic}; use an unsized format.")
    return element.upper()


def _check_field(mnemonic: str, field: str, text: str, forbidden: str, *, whitespace: bool = False) -> None:
    character = next((c for c in text if c in forbidden or (whitespace and c.isspace())), None)
    if character is not None:
        raise ValueError(f"LAS header {mnemonic} {field} cannot contain {character!r}: {text!r}.")


def _header_line(mnemonic: str, unit: str, value: object, description: str, *, las3: bool) -> str:
    """Format a header line, rejecting fields that the LAS delimiters would split differently."""
    text = "" if value is None else str(value)
    reserved = "{}|" if las3 else ""
    if not mnemonic or mnemonic[0] in "#~":
        raise ValueError(f"LAS header mnemonic {mnemonic!r} must be nonempty and cannot start with '#' or '~'.")
    _check_field(mnemonic, "mnemonic", mnemonic, ".:" + reserved, whitespace=True)
    _check_field(mnemonic, "unit", unit, ":" + reserved, whitespace=True)
    quoted = len(text) > 1 and text[0] == text[-1] == '"' and '"' not in text[1:-1]
    if not quoted:
        _check_field(mnemonic, "value", text, reserved)
    base, fmt, association = split_header_fields(description) if las3 else (description, None, None)
    if fmt is not None:
        _writable_format(fmt, mnemonic)
    _check_field(mnemonic, "description", base, ":" + reserved)
    prefix = f"{mnemonic}.{unit} {text} : "
    line = _single_line(prefix + description, f"LAS header {mnemonic}")
    # A quote in the unit can pair with a value's opening quote and expose a literal | or {format}.
    if las3 and '"' in prefix and split_header_fields(line) != ((prefix + base).rstrip(), fmt, association):
        raise ValueError(f"LAS header {mnemonic} contains ambiguous double quotes.")
    return line + "\n"


def _well_lines(las: lasio.LASFile, index: dict[str, str], *, las3: bool, separator: str) -> list[str]:
    unit = str(las.curves[0].unit)
    lines = [_header_line(name, unit, value, str(las.well[name].descr), las3=las3) for name, value in index.items()]
    for item in las.well:
        if item.mnemonic.upper() not in index:
            value = _header_value(item, separator) if las3 else item.value
            lines.append(_header_line(item.original_mnemonic, item.unit, value, item.descr, las3=las3))
    if las3:
        required = {"ca": ("PROV", "UWI", "LIC"), "us": ("STAT", "CNTY", "API")}
        country = las.well.get("CTRY")
        missing = list(required.get(str(country.value).strip().lower(), ())) if country is not None else []
        if not all(name in las.well for name in ("X", "Y", "HZCS", "GDAT")):
            missing.extend(("LATI", "LONG", "GDAT"))
        lines.extend(f"{name}. : {name}\n" for name in missing if name not in las.well)
    return lines


def _curve_format(curve: lasio.CurveItem, values: Iterable[object]) -> tuple[str, str]:
    description, fmt, association = split_header_fields(curve.descr)
    if fmt is None:
        fmt = "S" if any(isinstance(v, str) for v in values) else "F"
    element = _writable_format(fmt, curve.mnemonic)
    suffix = f" | {association}" if association else ""
    return f"{description} {{{fmt}}}{suffix}".strip(), element


def _data_value(value: object, fmt: str, null: Decimal, separator: str) -> str:
    if value is None or value == "":
        return _fixed(null)
    if fmt in ("F", "E", "I") or isinstance(value, Real | Decimal):
        number = _decimal(value)
        if number.is_nan() or number == null:
            return _fixed(null)
        if not number.is_finite():
            raise ValueError(f"Invalid numeric LAS value: {value!r}")
        if fmt == "I":
            if number != number.to_integral_value():
                raise ValueError(f"Non-integer LAS value for I: {value!r}")
            return str(int(number))
        if fmt == "E":
            return format(number, "E")
        if fmt == "F":
            return _fixed(number)
    text = _single_line(str(value), "LAS string")
    if '"' in text:
        if text.startswith('"') or '""' in text or separator in text:
            raise ValueError("LAS string cannot be represented with the selected delimiter and embedded quotes.")
        return text
    return f'"{text}"'


def write_las_to_stream(
    las: lasio.LASFile,
    *,
    null_value: int | float,
    dataset_type: Literal["log", "core"] = "log",
    version: Literal["2.0", "3.0"] = "3.0",
) -> StringIO:
    """Write one unwrapped Log or Core data set without modifying the input LASFile."""
    if version not in ("2.0", "3.0") or dataset_type not in ("log", "core"):
        raise ValueError(f"Unsupported LAS version or dataset type: {version}, {dataset_type}")
    las3 = version == "3.0"
    core = dataset_type == "core"
    if core and not las3:
        raise ValueError("LAS 2 cannot represent a LAS 3 Core data set.")
    if las3 and las.other.strip():
        raise ValueError("LAS 3 cannot represent nonempty ~Other content.")
    null = _decimal(null_value)
    if not null.is_finite() or null != _decimal(las.well["NULL"].value):
        raise ValueError("The null value must match the LAS well header and be finite.")
    index = las.curves[0].data if las.curves else None
    if index is None or not len(index):
        raise ValueError("LAS data must contain at least one row.")
    index_headers = _index_headers(index, log=not core, null=null)
    if not las3:
        _check_las2_index(las.curves[0], index_headers)

    dlm_item = las.version.get("DLM") if las3 else None
    dlm = str(dlm_item.value or "SPACE").strip().upper() if dlm_item is not None else "SPACE"
    if dlm not in DELIMITERS:
        raise ValueError(f"Unsupported LAS delimiter: {dlm!r}")
    separator = DELIMITERS[dlm]
    stream = StringIO(newline="\n" if las3 else "\r\n")
    stream.write(f"~Version\nVERS. {version} : LAS version\nWRAP. NO : One line per sample\n")
    if las3:
        stream.write(f"DLM. {dlm} : Column delimiter\n")
    for item in las.version:
        if item.mnemonic.upper() not in {"VERS", "WRAP", "DLM"}:
            stream.write(_header_line(item.original_mnemonic, item.unit, item.value, item.descr, las3=las3))

    stream.write("~Well\n")
    stream.writelines(_well_lines(las, index_headers, las3=las3, separator=separator))
    parameter_section = "~Core_Parameter\n" if core else "~Parameter\n"
    parameters = [
        _header_line(
            item.original_mnemonic,
            item.unit,
            _header_value(item, separator, parameter=True) if las3 else item.value,
            item.descr,
            las3=las3,
        )
        for item in las.params
    ]
    if las3:
        stream.write(parameter_section)
        stream.writelines(parameters)
    stream.write("~Core_Definition\n" if core else "~Curve\n")
    formats = []
    for curve in las.curves:
        if curve.data is None or len(curve.data) != len(index):
            raise ValueError(f"LAS curves must have matching data lengths: {curve.mnemonic}.")
        description, fmt = _curve_format(curve, curve.data) if las3 else (curve.descr, "F")
        formats.append(fmt)
        stream.write(_header_line(curve.original_mnemonic, curve.unit, curve.value, description, las3=las3))
    if not las3:
        stream.write(parameter_section)
        stream.writelines(parameters)
        stream.write("~Other\n")
        for line in StringIO(las.other, newline=None):
            if line.lstrip().startswith("~"):
                raise ValueError("LAS 2 ~Other lines cannot start with '~'.")
            stream.write(line.rstrip("\n") + "\n")
    stream.write("~Core_Data | Core_Definition\n" if core else "~ASCII\n")
    for row in zip(*(curve.data for curve in las.curves), strict=True):
        stream.write(
            separator.join(_data_value(v, fmt, null, separator) for v, fmt in zip(row, formats, strict=True)) + "\n"
        )
    if not las3:
        _check_las2_characters(stream.getvalue())
    stream.seek(0)
    return stream
