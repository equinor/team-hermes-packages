import csv
import io
import re
from collections.abc import Iterator, Sequence
from copy import deepcopy
from decimal import Decimal, InvalidOperation, localcontext
from numbers import Integral, Real
from typing import Literal

import lasio

from .headers import split_header_fields, value_format

_DATA_TOKEN_PATTERN = re.compile(r'"(?:[^"]|"")*"|\S+')
_QUOTED_HEADER_VALUE = re.compile(r'"[^"]*"')
_LAS3_DLM_LINE = "DLM . SPACE : Column Data Section Delimiter\n"
_FLOAT64_INTEGER_LIMIT = 2**53
_LINE_BREAKS = "\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029"


def _parse_decimal(text: str) -> Decimal | None:
    """Parse exactly so that integers beyond float precision are not rounded to a neighbour."""
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def _validate_numeric_integer_precision(number: Decimal) -> None:
    if number.is_finite() and number == number.to_integral_value() and abs(number) >= _FLOAT64_INTEGER_LIMIT:
        raise ValueError(
            f"LAS numeric integer {number} reaches the safe float64 integer limit; refusing potentially lossy output."
        )


def _null_value_as_decimal(null_value: int | float) -> Decimal:
    return Decimal(str(null_value))


def _normalize_null_values(data_line: str, null_value: int | float) -> str:
    null_decimal = _null_value_as_decimal(null_value)

    def normalize_token(match: re.Match[str]) -> str:
        token = match.group(0)
        if token.startswith('"'):
            return token
        number = _parse_decimal(token)
        if number is None:
            return token
        if number.is_nan() or number == null_decimal:
            return str(null_value).rjust(len(token))
        return token

    return _DATA_TOKEN_PATTERN.sub(normalize_token, data_line)


def _convert_section_title(line: str, dataset_type: Literal["log", "core"]) -> str:
    parameter_name = "Core_Parameter" if dataset_type == "core" else "Parameter"
    line = re.sub(r"^(\s*~)Params\b", rf"\g<1>{parameter_name}", line, count=1, flags=re.IGNORECASE)
    if dataset_type == "core":
        line = re.sub(
            r"^(\s*~)Curve(?:\s+Information)?\b", r"\g<1>Core_Definition", line, count=1, flags=re.IGNORECASE
        )
        line = re.sub(r"^(\s*~)ASCII\b", r"\g<1>Core_Data | Core_Definition", line, count=1, flags=re.IGNORECASE)
    return line


def _order_sections(lines: list[str], dataset_type: Literal["log", "core"]) -> None:
    definition = "~Core_Definition" if dataset_type == "core" else "~Curve"
    parameter = "~Core_Parameter" if dataset_type == "core" else "~Parameter"
    data = "~Core_Data" if dataset_type == "core" else "~ASCII"
    definition_start = next(i for i, line in enumerate(lines) if line.lstrip().startswith(definition))
    parameter_start = next(i for i, line in enumerate(lines) if line.lstrip().startswith(parameter))
    data_start = next(i for i, line in enumerate(lines) if line.lstrip().startswith(data))
    if definition_start < parameter_start:
        lines[definition_start:data_start] = (
            lines[parameter_start:data_start] + lines[definition_start:parameter_start]
        )


def _convert_version_line(line: str) -> str:
    if re.match(r"\s*VERS\s*\.", line, re.IGNORECASE):
        line = re.sub(r"(VERS\s*\.\s*)\S+", r"\g<1>3.0", line, count=1, flags=re.IGNORECASE)
        line = re.sub(r"(VERSION\s*)[\d.]+", r"\g<1>3.0", line, count=1, flags=re.IGNORECASE)
    return line


def _conversion_section(line: str) -> str:
    stripped = line.strip()
    if stripped.upper().startswith("~V"):
        return "version"
    if re.match(r"~Other\b", stripped, re.IGNORECASE):
        return "other"
    if stripped.upper().startswith("~A"):
        return "data"
    if re.match(r"~(?:Params|Parameter|Core_Parameter)\b", stripped, re.IGNORECASE):
        return "parameter"
    if re.match(r"~Curve(?:\s+Information)?\b", stripped, re.IGNORECASE):
        return "definition"
    return "header"


def _convert_las2_content_line(line: str, section: str, source_separator: str | None, null_value: int | float) -> str:
    stripped = line.strip()
    if section == "other" and stripped:
        raise ValueError("LAS 3 cannot represent the LAS 2 ~Other section without conversion.")
    if not stripped or stripped.startswith("#") or section == "other":
        return line
    if section == "data":
        return _normalize_null_values(line, null_value)
    if source_separator is not None and section in ("parameter", "definition"):
        return _convert_parameter_line_delimiters(line, source_separator, null_value)
    if section == "parameter":
        return _convert_parameter_line_delimiters(line, " ", null_value)
    return line


def _source_separator(source_delimiter: str) -> str | None:
    source_delimiter = source_delimiter.upper() or "SPACE"
    if source_delimiter not in ("SPACE", "COMMA", "TAB"):
        raise ValueError(f"Unsupported LAS delimiter: {source_delimiter}")
    return {"COMMA": ",", "TAB": "\t"}.get(source_delimiter)


def _convert_las2_lines(
    content: str, dataset_type: Literal["log", "core"], source_separator: str | None, null_value: int | float
) -> Iterator[tuple[str, str, str]]:
    """Yield (section, original line, converted line) for each LAS 2 line."""
    section = "header"
    for line in content.splitlines(keepends=True):
        if line.strip().startswith("~"):
            section = _conversion_section(line)
            yield section, line, _convert_section_title(line, dataset_type)
        else:
            yield section, line, _convert_las2_content_line(line, section, source_separator, null_value)


def _is_dlm_line(line: str) -> bool:
    return re.match(r"\s*DLM\s*\.", line.strip(), re.IGNORECASE) is not None


def _convert_las2_version_line(original: str, converted: str) -> str:
    return _LAS3_DLM_LINE if _is_dlm_line(original) else _convert_version_line(converted)


def convert_las2_to_las3(
    content: str,
    *,
    null_value: int | float,
    dataset_type: Literal["log", "core"] = "log",
    source_delimiter: str = "SPACE",
) -> str:
    """Convert lasio's LAS 2.0 output to the existing LAS 3.0 log layout."""
    if dataset_type not in ("log", "core"):
        raise ValueError(f"Unsupported LAS dataset type: {dataset_type}")
    output_lines: list[str] = []
    previous_section = "header"
    dlm_present = False
    for section, original, line in _convert_las2_lines(
        content, dataset_type, _source_separator(source_delimiter), null_value
    ):
        # LAS 3 requires DLM, so add it at the end of a version section that lacks one.
        if previous_section == "version" and not dlm_present and original.strip().startswith("~"):
            output_lines.append(_LAS3_DLM_LINE)
        previous_section = section
        if section == "version":
            line = _convert_las2_version_line(original, line)
            dlm_present = dlm_present or _is_dlm_line(original)
        if section != "other":
            output_lines.append(line)
    _order_sections(output_lines, dataset_type)
    return "".join(output_lines)


def _numeric_value(value: object) -> Decimal:
    text = str(float(value)) if isinstance(value, Real) and not isinstance(value, Integral) else str(value)
    number = _parse_decimal(text)
    if number is None or not number.is_finite():
        raise ValueError(f"Invalid numeric LAS value: {value!r}")
    _validate_numeric_integer_precision(number)
    return number


def _fixed_decimal(number: Decimal) -> str:
    text = format(number, "f")
    return text if "." in text else f"{text}.0"


def _compute_step(index: Sequence[float]) -> Decimal:
    values = [_numeric_value(value) for value in index]
    if len(values) < 2:
        return Decimal(0)
    diffs = [after - before for before, after in zip(values, values[1:], strict=False)]
    return diffs[0] if all(diff == diffs[0] for diff in diffs) else Decimal(0)


def _validate_log_index(index: Sequence[float], null_value: Decimal) -> None:
    previous: Decimal | None = None
    direction = 0
    for row, value in enumerate(index, start=1):
        try:
            current = _numeric_value(value)
        except ValueError as exc:
            raise ValueError(f"Invalid LAS 3 log index at row {row}: {value!r}") from exc
        if current == null_value:
            raise ValueError(f"LAS 3 log index at row {row} must not be NULL.")
        if previous is not None:
            difference = current - previous
            current_direction = (difference > 0) - (difference < 0)
            if not current_direction or (direction and current_direction != direction):
                raise ValueError("LAS 3 log index must be continuously increasing or decreasing.")
            direction = current_direction
        previous = current


def _pad_numeric_value(text: str, width: int, format_spec: str) -> str:
    if len(text) > width:
        raise ValueError(f"LAS value {text} exceeds the width of format {format_spec}.")
    return text.rjust(width)


def _format_exponential_value(number: Decimal, format_spec: str, pattern: re.Match[str]) -> str:
    integer_digits, decimal_digits, exponent_digits = (len(group) for group in pattern.groups())
    exponent = number.adjusted() - integer_digits + 1 if number else 0
    if len(str(abs(exponent))) > exponent_digits:
        raise ValueError(f"LAS value {number} exceeds the exponent width of format {format_spec}.")
    with localcontext() as context:
        context.prec = max(len(number.as_tuple().digits), integer_digits + decimal_digits + 1)
        mantissa = format(number.scaleb(-exponent), f".{decimal_digits}f")
    sign = "-" if mantissa.startswith("-") else ""
    integer, fraction = mantissa.lstrip("-").split(".")
    mantissa = f"{sign}{integer.zfill(integer_digits)}.{fraction}"
    text = f"{mantissa}E{'+' if exponent >= 0 else '-'}{abs(exponent):0{exponent_digits}d}"
    if Decimal(text) != number:
        raise ValueError(f"LAS value {number} would lose precision under format {format_spec}.")
    return text


def _format_float_value(number: Decimal, format_spec: str, pattern: re.Match[str]) -> str:
    width, precision = pattern.groups()
    if width is None or precision is None:
        return _fixed_decimal(number)
    if int(width) < int(precision) + 2:
        raise ValueError(f"Invalid LAS format: {format_spec!r}")
    text = format(number, f".{precision}f")
    if "." not in text:
        text += "."
    if Decimal(text) != number:
        raise ValueError(f"LAS value {number} would lose precision under format {format_spec}.")
    return _pad_numeric_value(text, int(width), format_spec)


def _format_numeric_value(number: Decimal, format_spec: str) -> str:
    float_format = re.fullmatch(r"F(?:(\d+)\.(\d+))?", format_spec, re.IGNORECASE)
    if float_format:
        return _format_float_value(number, format_spec, float_format)
    integer_format = re.fullmatch(r"I(\d*)", format_spec, re.IGNORECASE)
    if integer_format:
        if number != number.to_integral_value():
            raise ValueError(f"Non-integer LAS value for {format_spec}: {number}")
        text = str(int(number))
        width = integer_format.group(1)
        if width:
            if int(width) == 0:
                raise ValueError(f"Invalid LAS format: {format_spec!r}")
            return _pad_numeric_value(text, int(width), format_spec)
        return text

    exponential_format = re.fullmatch(r"E(0+)\.(0+)E\+(0+)", format_spec, re.IGNORECASE)
    if exponential_format:
        return _format_exponential_value(number, format_spec, exponential_format)
    if format_spec.upper() == "E":
        mantissa, exponent, power = format(number, "E").partition("E")
        return (mantissa if "." in mantissa else f"{mantissa}.0") + exponent + power
    raise ValueError(f"Unsupported LAS format: {format_spec!r}")


def _format_text_value(
    value: object, format_spec: str, string_format: re.Match[str] | None, missing: bool, null_value: Decimal
) -> str:
    if missing:
        text = _fixed_decimal(null_value)
        if string_format and string_format.group(1):
            width = int(string_format.group(1))
            if width == 0:
                raise ValueError(f"Invalid LAS format: {format_spec!r}")
            return _pad_numeric_value(text, width, format_spec)
        return text
    text = str(value)
    if any(character in text for character in _LINE_BREAKS):
        raise ValueError("LAS 3 strings cannot contain line breaks.")
    if string_format and string_format.group(1):
        width = int(string_format.group(1))
        if width == 0 or len(text) > width:
            raise ValueError(f"LAS string {text!r} does not fit format {format_spec}.")
        text = text.ljust(width)
    if '"' in text:
        if text.startswith('"') or '""' in text or any(character.isspace() for character in text):
            raise ValueError("LAS 3 strings with embedded double quotes cannot be represented with SPACE delimiters.")
        return text
    return f'"{text}"'


def _convert_parameter_delimiter(value: object, separator: str, null_value: int | float) -> str:
    if not str(value).strip():
        return ""
    fields = next(csv.reader([str(value)], delimiter=separator, skipinitialspace=True, strict=True))
    formatted = []
    for field in fields:
        field = field.strip()
        if not field:
            field = str(null_value)
        if '"' in field and (field.startswith('"') or field.endswith('"') or '""' in field):
            raise ValueError("LAS parameter values containing double quotes cannot be converted to SPACE delimiters.")
        formatted.append(f'"{field}"' if any(character.isspace() for character in field) else field)
    return " ".join(formatted)


def _convert_parameter_line_delimiters(line: str, separator: str, null_value: int | float) -> str:
    newline = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
    content, format_spec, association = split_header_fields(line.rstrip("\r\n"))
    item = lasio.reader.read_header_line(content)
    if item["name"].casefold() == "dlm":
        return line
    value = item["value"]
    if separator == " ":
        if not value or value.startswith('"') or not any(character.isspace() for character in value):
            return line
        if format_spec is None:
            if item["unit"] or all(_parse_decimal(token) is not None for token in value.split()):
                return line
        elif value_format(format_spec)[:1].upper() in ("F", "E", "I"):
            return line
        value = _format_data_value(value, format_spec or "S", _null_value_as_decimal(null_value))
    elif not _QUOTED_HEADER_VALUE.fullmatch(value):
        value = _convert_parameter_delimiter(value, separator, null_value)
    rebuilt = f"{item['name']}.{item['unit']} {value} : {item['descr']}"
    if format_spec is not None:
        rebuilt += f" {{{format_spec}}}"
    if association is not None:
        associations = next(csv.reader([association], delimiter=separator, skipinitialspace=True, strict=True))
        rebuilt += f" | {' '.join(associations)}"
    return rebuilt + newline


def _format_data_value(value: object, format_spec: str, null_value: Decimal) -> str:
    format_spec = value_format(format_spec)
    numeric_format = format_spec[:1].upper() in ("F", "E", "I")
    string_format = re.fullmatch(r"S(\d*)", format_spec, re.IGNORECASE)
    if not numeric_format and not (string_format or re.fullmatch(r"[DMYhms/:\s.\-]+", format_spec)):
        raise ValueError(f"Unsupported LAS format: {format_spec!r}")
    number = None
    if value is not None:
        number = _parse_decimal(str(value))
    textual_string = isinstance(value, str) and not numeric_format
    missing = (
        value is None
        or value == ""
        or (not textual_string and number is not None and (number.is_nan() or number == null_value))
    )
    if numeric_format:
        return _format_numeric_value(null_value if missing else _numeric_value(value), format_spec)
    return _format_text_value(value, format_spec, string_format, missing, null_value)


def _complete_las3_well_headers(header: lasio.LASFile) -> None:
    well_mnemonics = {item.mnemonic.upper() for item in header.well}
    country = header.well.get("CTRY")
    if country is not None and str(country.value).strip().casefold() == "ca":
        for mnemonic, description in (("PROV", "Province"), ("UWI", "Unique Well ID"), ("LIC", "License Number")):
            if mnemonic not in well_mnemonics:
                header.well[mnemonic] = lasio.HeaderItem(mnemonic=mnemonic, value="", descr=description)
    coordinate_sets = ({"LATI", "LONG", "GDAT"}, {"X", "Y", "HZCS", "GDAT"})
    if not any(coordinate_set <= well_mnemonics for coordinate_set in coordinate_sets):
        for mnemonic, description in (("LATI", "Latitude"), ("LONG", "Longitude"), ("GDAT", "Geodetic Datum")):
            if mnemonic not in well_mnemonics:
                header.well[mnemonic] = lasio.HeaderItem(mnemonic=mnemonic, value="", descr=description)


def _las3_header(las: lasio.LASFile) -> tuple[lasio.LASFile, list[str]]:
    header = lasio.LASFile()
    header.version = deepcopy(las.version)
    header.well = deepcopy(las.well)
    header.params = deepcopy(las.params)
    header.other = las.other
    _complete_las3_well_headers(header)
    formats = []
    for curve in las.curves:
        description, format_spec, association = split_header_fields(curve.descr)
        if curve.data is None:
            raise ValueError(f"LAS curve {curve.mnemonic} has no data.")
        if format_spec is None:
            format_spec = "S" if any(isinstance(value, str) for value in curve.data) else "F"
        formats.append(format_spec)
        description += f" {{{format_spec}}}"
        if association is not None:
            description += f" | {association}"
        header.append_curve(curve.original_mnemonic, [], unit=curve.unit, value=curve.value, descr=description.strip())
    return header, formats


def _well_values_to_quote(las: lasio.LASFile) -> list[tuple[lasio.HeaderItem, str]]:
    values: list[tuple[lasio.HeaderItem, str]] = []
    for item in las.well:
        value = item.value
        if isinstance(value, str):
            if any(character in value for character in _LINE_BREAKS):
                raise ValueError(f"LAS well header {item.mnemonic} cannot contain line breaks.")
            if '"' in value:
                raise ValueError(f"LAS well header {item.mnemonic} contains unsupported double quotes.")
            if " " in value or any(character in value for character in "{}|"):
                values.append((item, value))
    return values


def _quote_parameter_values(header: lasio.LASFile, separator: str | None, null_value: Decimal) -> None:
    for item in header.params:
        value = item.value
        if not isinstance(value, str) or not value:
            continue
        if any(character in value for character in _LINE_BREAKS):
            raise ValueError(f"LAS parameter {item.mnemonic} cannot contain line breaks.")
        if _QUOTED_HEADER_VALUE.fullmatch(value):
            continue

        _, format_spec, _ = split_header_fields(item.descr)
        if format_spec is not None and format_spec[:1].upper() in ("A", "F", "E", "I"):
            continue
        if '"' in value:
            raise ValueError(f"LAS parameter {item.mnemonic} contains unsupported double quotes.")
        has_whitespace = any(character.isspace() for character in value)
        has_separator = separator is not None and separator in value
        if not (has_whitespace or has_separator or any(character in value for character in "{}|")):
            continue
        if format_spec is None and (has_separator or value.strip()):
            fields = value.split(separator)
            if all(not field.strip() or _parse_decimal(field) is not None for field in fields):
                continue
        if separator is None and has_whitespace:
            item.value = _format_data_value(value, format_spec or "S", null_value)
        else:
            item.value = f'"{value}"'


def _validated_null_value(las: lasio.LASFile, null_value: int | float) -> Decimal:
    sentinel = _null_value_as_decimal(null_value)
    if not sentinel.is_finite():
        raise ValueError("The LAS null value must be finite.")
    if _parse_decimal(str(las.well["NULL"].value)) != sentinel:
        raise ValueError("The null value must match the LAS well header.")
    return sentinel


def _numeric_core_index(las: lasio.LASFile) -> Sequence[float] | None:
    candidate = las.curves[0].data if las.curves else None
    if candidate is None:
        return None
    try:
        for value in candidate:
            _numeric_value(value)
    except ValueError:
        return None
    return candidate


def _las3_index(las: lasio.LASFile, dataset_type: Literal["log", "core"], sentinel: Decimal) -> Sequence[float] | None:
    if dataset_type == "core":
        return _numeric_core_index(las)
    index = las.index if las.curves else None
    if index is None or not len(index):
        raise ValueError("LAS 3 log index must contain at least one value.")
    _validate_log_index(index, sentinel)
    return index


def _index_header_values(
    index: Sequence[float] | None, *, fallback: Decimal | None = None
) -> tuple[str | None, str | None, str]:
    # lasio estimates STEP from only the first two rows.
    step = _compute_step(index) if index is not None else Decimal(0)
    start = _fixed_decimal(_numeric_value(index[0])) if index is not None and len(index) else None
    stop = _fixed_decimal(_numeric_value(index[-1])) if index is not None and len(index) else None
    if index is None and fallback is not None:
        start = stop = _fixed_decimal(fallback)
    return start, stop, _fixed_decimal(step)


def _write_las3(
    las: lasio.LASFile, null_value: int | float, dataset_type: Literal["log", "core"], index: Sequence[float] | None
) -> io.StringIO:
    sentinel = _null_value_as_decimal(null_value)
    start, stop, step = _index_header_values(index, fallback=sentinel if dataset_type == "core" else None)
    header, formats = _las3_header(las)
    for item, value in _well_values_to_quote(header):
        item.value = f'"{value}"'
    dlm_item = header.version.get("DLM")
    source_delimiter = str(dlm_item.value or "SPACE").strip().upper() if dlm_item is not None else "SPACE"
    _quote_parameter_values(header, _source_separator(source_delimiter), sentinel)
    stream = io.StringIO()
    header.write(stream, version=2.0, wrap=False, STRT=start, STOP=stop, STEP=step)
    stream = io.StringIO(
        convert_las2_to_las3(
            stream.getvalue(),
            null_value=null_value,
            dataset_type=dataset_type,
            source_delimiter=source_delimiter,
        )
    )
    stream.seek(0, io.SEEK_END)
    for row in zip(*(curve.data for curve in las.curves), strict=True):
        stream.write(
            " ".join(
                _format_data_value(value, format_spec, sentinel)
                for value, format_spec in zip(row, formats, strict=True)
            )
            + "\n"
        )
    return io.StringIO(stream.getvalue())


def _write_las2(las: lasio.LASFile) -> io.StringIO:
    curve_lengths = []
    for curve in las.curves:
        if curve.data is None:
            raise ValueError(f"LAS curve {curve.mnemonic} has no data.")
        curve_lengths.append((curve.mnemonic, len(curve.data)))
        for value in curve.data:
            if not isinstance(value, str):
                number = _parse_decimal(str(value))
                if number is not None:
                    _validate_numeric_integer_precision(number)
    if curve_lengths and any(length != curve_lengths[0][1] for _, length in curve_lengths[1:]):
        mismatched = ", ".join(f"{mnemonic}={length}" for mnemonic, length in curve_lengths)
        raise ValueError(f"LAS 2 curves must have matching data lengths: {mismatched}.")
    start, stop, step = _index_header_values(las.index if las.curves else None)
    output_las = deepcopy(las)
    dlm_item = output_las.version.get("DLM")
    if dlm_item is not None:
        dlm_item.value = "SPACE"
    stream = io.StringIO()
    output_las.write(stream, version=2.0, STRT=start, STOP=stop, STEP=step, fmt="%.17g")
    return io.StringIO(_expand_las2_exponential_values(stream.getvalue()))


def _expand_las2_exponential_values(content: str) -> str:
    output: list[str] = []
    in_data_section = False
    for line in content.splitlines(keepends=True):
        if line.lstrip().startswith("~"):
            in_data_section = line.lstrip()[1:2].upper() == "A"
        elif in_data_section and line.strip() and not line.lstrip().startswith("#"):

            def expand(match: re.Match[str]) -> str:
                token = match.group(0)
                if token.startswith('"') or not re.search(r"[eE]", token):
                    return token
                number = _parse_decimal(token)
                return format(number, "f") if number is not None else token

            line = _DATA_TOKEN_PATTERN.sub(expand, line)
        output.append(line)
    return "".join(output)


def write_las_to_stream(
    las: lasio.LASFile,
    *,
    null_value: int | float,
    dataset_type: Literal["log", "core"] = "log",
    version: Literal["2.0", "3.0"] = "3.0",
) -> io.StringIO:
    if version not in ("2.0", "3.0"):
        raise ValueError(f"Unsupported LAS version: {version}")
    if version == "2.0" and dataset_type != "log":
        raise ValueError("LAS 2 cannot represent a LAS 3 Core data set.")
    sentinel = _validated_null_value(las, null_value)
    if version == "2.0":
        return _write_las2(las)
    return _write_las3(las, null_value, dataset_type, _las3_index(las, dataset_type, sentinel))
