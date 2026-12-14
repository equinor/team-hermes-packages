import lasio
import polars as pl
import pytest

from team_hermes.las import LasParseError, read_las, write_las_to_stream
from team_hermes.las.reader import find_header_item


@pytest.mark.parametrize(
    ("data_section", "curve"),
    [
        ("Log_Data", "DEPT"),
        ("LOG_DATA|LOG_DEFINITION", "DEPT"),
        ("Log_Data | Shared_Definition[1]", "SHARED"),
        ("ASCII", "LEGACY"),
    ],
)
def test_read_las_selects_definition_for_data_section(data_section: str, curve: str) -> None:
    content = f"""~Version
VERS. 3.0 : version
~Well
WELL. TEST : well
~Log_Definition
DEPT.M : depth
~Shared_Definition[1]
SHARED.M : shared depth
~Curve Information
LEGACY.M : legacy depth
~{data_section}
100
"""

    data, metadata = read_las(content.encode(), "definitions.las")

    assert data[0].to_dict(as_series=False) == {curve: [100]}
    assert list(metadata[0]["curves"]) == [curve]


@pytest.mark.parametrize("definition", ["Core_Definition", "Log_Definition_extra"])
def test_read_las_does_not_use_unrelated_definitions(definition: str) -> None:
    content = _las3_file("DEPT.M : depth", "100").replace(b"~Core_Data | Core_Definition", b"~Log_Data")
    content = content.replace(b"~Core_Definition", f"~{definition}".encode())

    with pytest.raises(LasParseError, match="0 columns declared but 1 values"):
        read_las(content, "missing-definition.las")


def test_read_las_keeps_shared_definitions_for_multiple_data_sections() -> None:
    content = b"""~Version
VERS. 3.0 : version
WRAP. NO : wrap
DLM. SPACE : delimiter
~Well
WELL. TEST : well
~Core_Definition[1]
DEPT.M : depth
~Core_Data[1] | Core_Definition[1]
100
~Core_Data[2] | Core_Definition[1]
200
"""
    data, metadata = read_las(content, "example.las")
    assert [frame.row(0) for frame in data] == [(100,), (200,)]
    assert [list(section["curves"]) for section in metadata] == [["DEPT"], ["DEPT"]]


def test_read_las_skips_comments_and_blank_lines_when_finding_version_and_delimiter() -> None:
    content = b"""~Version
# Version section comment

VERS. 3.0 : version
# Delimiter comment

DLM. SPACE : delimiter
~Well
WELL. TEST : well
~Core_Definition
DEPTH.M : depth {F}
~Core_Data | Core_Definition
100
"""

    data, _ = read_las(content, "comments.las")

    assert data[0].row(0) == (100,)


def test_declared_time_format_preserves_leading_zeroes() -> None:
    data, _ = read_las(
        _las3_file("DEPTH.M : depth {F}\nTIME. : hour {hh}", '100 "01"\n101 "02"'),
        "time.las",
    )

    assert data[0]["TIME"].to_list() == ["01", "02"]


@pytest.mark.parametrize("format_spec", ["AS", "as8;0ms", "Ahh;0ms"])
def test_array_text_formats_preserve_leading_zeroes_and_nulls(format_spec: str) -> None:
    data, metadata = read_las(
        _las3_file(
            f"DEPTH.M : depth {{F}}\nCHAN[1]. : first {{{format_spec}}}\nCHAN[2]. : second {{{format_spec}}}",
            '100.0 001 002\n101.0 -9999 "-9999"',
        ),
        "array.las",
    )

    assert data[0].rows() == [(100.0, "001", "002"), (101.0, None, "-9999")]
    assert metadata[0]["curves"]["CHAN[1]"]["format"] == format_spec


@pytest.mark.parametrize("empty_fields", [1, 2])
def test_tab_delimited_empty_fields_before_quoted_text(empty_fields: int) -> None:
    curves = "\n".join(
        ["DEPTH.M : depth {F}", *(f"VALUE{i}. : value {{F}}" for i in range(empty_fields)), "TEXT. : text {S}"]
    )
    data, _ = read_las(
        _las3_file(curves, "100.0" + "\t" * (empty_fields + 1) + '"sand stone"', "TAB"),
        "tab.las",
    )

    assert data[0].row(0) == (100.0, *([-9999.0] * empty_fields), "sand stone")


@pytest.mark.parametrize(("delimiter", "separator"), [("COMMA", ","), ("TAB", "\t")])
@pytest.mark.parametrize("null_value", ["-9999", "-999.25"])
def test_missing_delimited_values_use_null_sentinel_without_changing_quoted_text(
    delimiter: str, separator: str, null_value: str
) -> None:
    row = separator.join(["100", "", f'"{null_value}"', ""])
    curves = "DEPTH.M : depth {F}\nMISSING.M : missing {F}\nTEXT. : text {S}\nEMPTY_TEXT. : empty text {S}"
    data, _ = read_las(_las3_file(curves, row, delimiter, null_value), "missing-values.las")

    assert data[0].row(0) == (100, float(null_value), null_value, None)


@pytest.mark.parametrize(
    ("format_spec", "values", "expected"),
    [
        ("AF;0ms;10ft", [1.25, 2.5], [1.25, 2.5]),
        ("A;0ms", [1.25, 2.5], [1.25, 2.5]),
        ("AF8.2;0ms", [1.25, 2.5], [1.25, 2.5]),
        ("AI5;0ms", [1, 2], [1, 2]),
        ("AE0.00E+00;0ms", [1.25, 2.5], [1.25, 2.5]),
        ("AS;0ms", ["001", "002"], ["001", "002"]),
        ("Ahh;0ms", ["01", "02"], ["01", "02"]),
    ],
)
def test_array_formats_round_trip_through_writer(
    format_spec: str, values: list[float] | list[str], expected: list[float] | list[str]
) -> None:
    las = lasio.LASFile()
    las.well["NULL"].value = -9999
    las.append_curve("DEPTH", [100.0, 101.0], unit="M", descr="Depth {F}")
    for index in (1, 2):
        las.append_curve(f"CHAN[{index}]", values, descr=f"Array {{{format_spec}}}")

    content = write_las_to_stream(las, null_value=-9999, dataset_type="core").getvalue()
    data, metadata = read_las(content.encode(), "array.las")

    for index in (1, 2):
        assert data[0][f"CHAN[{index}]"].to_list() == expected
        assert metadata[0]["curves"][f"CHAN[{index}]"]["format"] == format_spec


@pytest.mark.parametrize("country", ["CA", "ca"])
@pytest.mark.parametrize("license_number", [None, "0123456"])
def test_writer_completes_canadian_well_headers_without_mutating_input(
    country: str, license_number: str | None
) -> None:
    las = lasio.LASFile()
    las.well["NULL"].value = -9999
    las.well["CTRY"].value = country
    las.well["PROV"].value = "ALBERTA"
    las.well["UWI"].value = "100010200304W500"
    if license_number is not None:
        las.well["LIC"] = lasio.HeaderItem("LIC", value=license_number, descr="License Number")
    las.append_curve("DEPTH", [100.0], unit="M", descr="Depth {F}")

    content = write_las_to_stream(las, null_value=-9999, dataset_type="core").getvalue()
    _, metadata = read_las(content.encode(), "canada.las")
    well = metadata[0]["headers"]["well"]

    assert well["LIC"]["value"] == (license_number or "")
    assert well["PROV"]["value"] == "ALBERTA"
    assert well["UWI"]["value"] == "100010200304W500"
    if license_number is None:
        assert "LIC" not in las.well
    else:
        assert las.well["LIC"].value == license_number


@pytest.mark.parametrize("delimiter", ["SPACE", "COMMA", "TAB"])
def test_writer_quotes_scalar_parameter_text_and_preserves_numeric_intervals(delimiter: str) -> None:
    las = lasio.LASFile()
    las.well["NULL"].value = -9999
    las.version["DLM"] = lasio.HeaderItem("DLM", value=delimiter)
    separator = {"SPACE": " ", "COMMA": ",", "TAB": "\t"}[delimiter]
    las.params.append(lasio.HeaderItem("CONTR", value="DRILLING CO", descr="Contractor {S}"))
    las.params.append(lasio.HeaderItem("RIG", value="BIG RIG", descr="Rig"))
    las.params.append(lasio.HeaderItem("NOTE", value=f'"fine{separator}sand"', descr="Note {S}"))
    las.params.append(lasio.HeaderItem("BRACES", value="A{B}", descr="Braces {S}"))
    las.params.append(lasio.HeaderItem("PIPE", value="A|B", descr="Pipe"))
    las.params.append(lasio.HeaderItem("COMPANY", value=f"ACME{separator}Inc", descr="Company {S}"))
    las.params.append(lasio.HeaderItem("PADDED", value=" ACME ", descr="Padded company {S}"))
    las.params.append(lasio.HeaderItem("RUN_DEPTH", unit="M", value=f"100.0{separator}200.0", descr="Interval {F}"))
    las.params.append(lasio.HeaderItem("COUNTS", value=f"1{separator}2", descr="Counts"))
    las.append_curve("DEPTH", [100.0], unit="M", descr="Depth {F}")

    content = write_las_to_stream(las, null_value=-9999, dataset_type="core").getvalue()
    parameters = {
        header["name"]: header["value"]
        for line in content.split("~Core_Parameter", 1)[1].split("~Core_Definition", 1)[0].splitlines()[1:]
        if line.strip() and not line.lstrip().startswith("#")
        for header in [lasio.reader.read_header_line(line)]
    }

    assert parameters == {
        "CONTR": '"DRILLING CO"',
        "RIG": '"BIG RIG"',
        "NOTE": f'"fine{separator}sand"',
        "BRACES": '"A{B}"',
        "PIPE": '"A|B"',
        "COMPANY": f'"ACME{separator}Inc"',
        "PADDED": '" ACME "',
        "RUN_DEPTH": "100.0 200.0",
        "COUNTS": "1 2",
    }
    _, metadata = read_las(content.encode(), "parameters.las")
    parameter_headers = metadata[0]["headers"].get("Core_Parameter")
    assert isinstance(parameter_headers, dict)
    assert {name: item["value"] for name, item in parameter_headers.items()} == parameters
    assert parameter_headers["BRACES"]["format"] == "S"
    assert "association" not in parameter_headers["PIPE"]
    assert las.params["BRACES"].value == "A{B}"


def test_unquoted_string_can_contain_a_single_double_quote() -> None:
    data, _ = read_las(
        _las3_file("DEPTH.M : depth {F}\nREMARKS. : size {S}", '100 3"\n101 2"'),
        "quotes.las",
    )

    assert data[0]["REMARKS"].to_list() == ['3"', '2"']


@pytest.mark.parametrize(
    ("delimiter", "row", "expected"),
    [
        ("SPACE", '100   "fine   sand"', (100, "fine   sand")),
        ("COMMA", "100,", (100, -9999)),
        ("TAB", "100\t", (100, -9999)),
    ],
)
def test_read_las_preserves_quoted_spaces_and_valid_missing_values(
    delimiter: str, row: str, expected: tuple[int, str | None]
) -> None:
    content = f"""~Version
VERS. 3.0 : version
WRAP. NO : wrap
DLM. {delimiter} : delimiter
~Well
WELL. TEST : well
NULL. -9999 : null
~Core_Definition
DEPT.M : depth
ROCK. : description
~Core_Data | Core_Definition
{row}
"""
    data, _ = read_las(content.encode(), "example.las")
    assert data[0].row(0) == expected


@pytest.mark.parametrize(("delimiter", "separator"), [("SPACE", " "), ("COMMA", ","), ("TAB", "\t")])
def test_read_las_rejects_doubled_double_quotes_in_quoted_values(delimiter: str, separator: str) -> None:
    content = _las3_file(
        "DEPTH.M : depth {F}\nROCK. : description {S}",
        f'100{separator}"fine{separator}""sand"',
        delimiter,
    )

    with pytest.raises(LasParseError, match="cannot contain doubled double quotes"):
        read_las(content, "quotes.las")


def test_read_las_rejects_malformed_row_shape() -> None:
    content = b"""~Version
VERS. 3.0 : version
DLM. COMMA : delimiter
~Well
WELL. TEST : well
~Core_Definition
DEPT.M : depth
ROCK. : description
~Core_Data | Core_Definition
100
"""
    with pytest.raises(LasParseError, match="2 columns declared but 1 values"):
        read_las(content, "example.las")


def _las3_file(curves: str, rows: str, delimiter: str = "SPACE", null_value: str = "-9999") -> bytes:
    return f"""~Version
vers. 3.0 : version
wrap. NO : wrap
dlm. {delimiter} : delimiter
~Well
well. TEST : well
null. {null_value} : null
~Core_Definition
{curves}
~Core_Data | Core_Definition
{rows}
""".encode()


@pytest.mark.parametrize(("delimiter", "separator"), [("SPACE", " "), ("COMMA", ","), ("TAB", "\t")])
def test_declared_strings_preserve_ids_beyond_the_schema_inference_window(delimiter: str, separator: str) -> None:
    ids = [f"{index:05}" for index in range(101)] + ["A001"]
    rows = "\n".join(f'{index}{separator}"{value}"' for index, value in enumerate(ids))
    data, _ = read_las(_las3_file("DEPTH.M : depth {F}\nID. : identifier {s8}", rows, delimiter), "ids.las")

    assert data[0].schema["ID"] == pl.String
    assert data[0]["ID"].to_list() == ids


@pytest.mark.parametrize(("delimiter", "separator"), [("SPACE", " "), ("COMMA", ","), ("TAB", "\t")])
@pytest.mark.parametrize("null_value", ["-9999", "-999.25"])
def test_declared_strings_distinguish_missing_values_from_quoted_numeric_text(
    delimiter: str, separator: str, null_value: str
) -> None:
    rows = "\n".join(
        [
            separator.join(["100", null_value, f'"{null_value}"', null_value]),
            separator.join(["101", "0.2", '"00123"', f'"fine{separator}sand"']),
            separator.join(["102", "0.3", "00042", "0.001"]),
        ]
    )
    curves = "DEPTH.M : depth {F}\nVALUE.frac : value {F}\nID. : identifier {S}\nNOTE. : note {S}"
    data, _ = read_las(_las3_file(curves, rows, delimiter, null_value), "strings.las")

    assert data[0].rows() == [
        (100, float(null_value), null_value, None),
        (101, 0.2, "00123", f"fine{separator}sand"),
        (102, 0.3, "00042", "0.001"),
    ]


def test_single_string_column_can_contain_only_missing_values() -> None:
    data, _ = read_las(_las3_file("NOTE. : note {S}", "-9999"), "missing.las")

    assert data[0].schema["NOTE"] == pl.String
    assert data[0].rows() == [(None,)]


def test_inferred_string_column_nulls_are_cleared_across_parse_batches() -> None:
    rows = "\n".join(["-9999", *["1"] * 999, "sand"])

    data, _ = read_las(_las3_file("REMARKS. : remarks", rows), "inferred-string-null.las")

    assert data[0].schema["REMARKS"] == pl.String
    assert data[0]["REMARKS"][0] is None
    assert data[0]["REMARKS"][-1] == "sand"


def test_declared_numeric_column_near_null_sentinel_stays_numeric() -> None:
    data, _ = read_las(
        _las3_file("VALUE. : value {F}", "-9999.00000000000001\n-9999"),
        "numeric-null-collision.las",
    )

    assert data[0].schema["VALUE"] == pl.Float64
    assert data[0]["VALUE"].to_list() == [-9999.0, -9999.0]


def test_datetime_definition_preserves_description_format_and_association() -> None:
    content = _las3_file(
        "DEPTH.M : depth {F}\nTIME. : Recording time {DD/MM/YYYY hh:mm:ss} | RUN[1]",
        '100.0 "03/12/2026 12:34:56"',
    )
    data, metadata = read_las(content, "datetime.las")

    assert data[0].row(0) == (100.0, "03/12/2026 12:34:56")
    assert metadata[0]["curves"]["TIME"] == {
        "mnemonic": "TIME",
        "unit": "",
        "value": "",
        "description": "Recording time",
        "format": "DD/MM/YYYY hh:mm:ss",
        "association": "RUN[1]",
    }


def test_las3_parameter_metadata_keeps_format_characters_inside_quoted_values() -> None:
    content = b"""~Version
VERS. 3.0 : version
~Well
WELL. TEST : well
~Core_Parameter
TIME. "03/12/2026 12:34:56" : Recording time {DD/MM/YYYY hh:mm:ss} | RUN[1]
NOTE. "literal | {S}" : Note
~Core_Definition
DEPTH.M : depth {F}
~Core_Data
100
"""

    _, metadata = read_las(content, "parameters.las")

    parameters = metadata[0]["headers"].get("Core_Parameter")
    assert isinstance(parameters, dict)
    assert parameters["TIME"] == {
        "mnemonic": "TIME",
        "unit": "",
        "value": '"03/12/2026 12:34:56"',
        "description": "Recording time",
        "format": "DD/MM/YYYY hh:mm:ss",
        "association": "RUN[1]",
    }
    assert parameters["NOTE"] == {
        "mnemonic": "NOTE",
        "unit": "",
        "value": '"literal | {S}"',
        "description": "Note",
    }


@pytest.mark.parametrize(
    ("wrap", "rows"),
    [("NO", "100 -9999\n101 10"), ("YES", "100\n-9999\n101\n10")],
)
def test_read_las2_with_optional_wrapping_preserves_metadata_and_null_sentinel(wrap: str, rows: str) -> None:
    content = f"""~V
VERS. 2.0 : version
WRAP. {wrap} : wrap
~W
WELL. TEST : well
STRT.M 100 : start
STOP.M 101 : stop
STEP.M 1 : step
NULL. -9999 : null
~C
DEPT.M : depth
GR.API : Gamma {{S}} | original description
~P
RUN. 1 : run
~O
Free-form metadata
~A
{rows}
"""
    data, metadata = read_las(content.encode(), "example.las")
    assert data[0].columns == ["DEPT", "GR"]
    assert data[0].rows() == [(100.0, -9999.0), (101.0, 10.0)]
    assert metadata[0]["headers"]["well"]["WELL"]["value"] == "TEST"
    assert metadata[0]["headers"]["other"] == "Free-form metadata"
    assert metadata[0]["curves"]["GR"] == {
        "mnemonic": "GR",
        "unit": "API",
        "value": "",
        "description": "Gamma {S} | original description",
    }


@pytest.mark.parametrize(("delimiter", "separator"), [("COMMA", ","), ("tab", "\t")])
@pytest.mark.parametrize("wrap", ["NO", "YES"])
def test_read_las2_honors_declared_delimiter(delimiter: str, separator: str, wrap: str) -> None:
    rows = (
        "100.0\n5.0\n101.0\n-999.25\n102.0\n10.0"
        if wrap == "YES"
        else f"100.0{separator}5.0\n101.0{separator}\n102.0{separator}10.0"
    )
    content = f"""~V
VERS. 2.0 : version
WRAP. {wrap} : wrap
DLM. {delimiter} : delimiter
~W
WELL. TEST : well
STRT.M 100 : start
STOP.M 102 : stop
STEP.M 1 : step
NULL. -999.25 : null
~C
DEPT.M : depth
GR.API : gamma
~A
{rows}
"""

    data, metadata = read_las(content.encode(), "delimited.las")

    assert data[0].rows() == [(100.0, 5.0), (101.0, -999.25), (102.0, 10.0)]
    assert metadata[0]["headers"]["version"]["DLM"]["value"] == delimiter
    assert metadata[0]["headers"]["version"]["WRAP"]["value"] == wrap


@pytest.mark.parametrize(
    ("delimiter", "rows", "count"),
    [
        ("SPACE", "100 1\n2 101 3 4", 2),
        ("SPACE", "100 1 2 101\n3 4", 4),
        ("TAB", "100 1 2", 1),
        ("COMMA", "100,1,2,3", 4),
    ],
)
def test_read_las2_rejects_mismatched_unwrapped_row_lengths(delimiter: str, rows: str, count: int) -> None:
    content = f"""~Version
VERS. 2.0 : version
WRAP. NO : wrap
DLM. {delimiter} : delimiter
~Well
WELL. TEST : well
STRT.M 100 : start
STOP.M 101 : stop
STEP.M 1 : step
NULL. -9999 : null
~Curve
DEPT.M : depth
A. : first
B. : second
~ASCII
{rows}
"""

    with pytest.raises(LasParseError, match=f"LAS 2 WRAP=NO data row 1 has {count} values; expected 3"):
        read_las(content.encode(), "mismatched-rows.las")


@pytest.mark.parametrize("wrap", ["NO", "YES"])
@pytest.mark.parametrize(
    ("delimiter", "row"),
    [
        ("SPACE", "100 9007199254740992"),
        ("SPACE", "100\t9007199254740993"),
        ("COMMA", "100,9007199254740992"),
        ("TAB", "100\t9007199254740993"),
    ],
)
def test_read_las2_rejects_integer_values_at_float64_precision_limit(wrap: str, delimiter: str, row: str) -> None:
    if wrap == "YES":
        separator = {"SPACE": " ", "COMMA": ",", "TAB": "\t"}[delimiter]
        row = "\n".join(row.split(separator)) if separator != " " else "\n".join(row.split())
    content = f"""~V
VERS. 2.0 : version
WRAP. {wrap} : wrap
DLM. {delimiter} : delimiter
~W
WELL. TEST : well
STRT.M 100 : start
STOP.M 100 : stop
STEP.M 0 : step
NULL. -9999 : null
~C
DEPT.M : depth
GR.API : gamma
~A
{row}
"""

    with pytest.raises(LasParseError, match="reaches the safe float64 integer limit"):
        read_las(content.encode(), "large-integer.las")


@pytest.mark.parametrize("value", ["9007199254740992", "-9007199254740993"])
def test_read_las3_rejects_integer_values_at_float64_precision_limit(value: str) -> None:
    content = _las3_file("VALUE. : value {F}", value)

    with pytest.raises(LasParseError, match="safe float64 integer limit"):
        read_las(content, "large-integer.las")


def test_read_las3_preserves_integer_just_below_float64_precision_limit() -> None:
    data, _ = read_las(_las3_file("VALUE. : value {F}", "9007199254740991"), "safe-integer.las")

    assert data[0].rows() == [(9007199254740991,)]


@pytest.mark.parametrize(
    ("wrap", "rows", "version_title", "curve_title", "data_title"),
    [
        ("NO", "100 5\n101 10", "Version", "Curves", "Asc"),
        ("YES", "100\n5\n101\n10", "Vers", "CurVeS", "ASc"),
    ],
)
def test_read_las2_matches_section_aliases_by_first_letter(
    wrap: str, rows: str, version_title: str, curve_title: str, data_title: str
) -> None:
    content = f"""~{version_title}
VERS. 2.0 : version
WRAP. {wrap} : wrap
~Wellbore
WELL. TEST : well
STRT.M 100 : start
STOP.M 101 : stop
STEP.M 1 : step
NULL. -9999 : null
~{curve_title}
DEPT.M : depth
GR.API : gamma
~Parameters
RUN. 1 : run
~Others
Free-form metadata
~{data_title}
{rows}
"""
    data, metadata = read_las(content.encode(), "example.las")
    assert data[0].columns == ["DEPT", "GR"]
    assert data[0].rows() == [(100.0, 5.0), (101.0, 10.0)]
    assert list(metadata[0]["curves"]) == ["DEPT", "GR"]
    assert metadata[0]["headers"]["version"]["VERS"]["value"] == "2.0"
    assert metadata[0]["headers"]["well"]["WELL"]["value"] == "TEST"
    assert metadata[0]["headers"].get("Parameters") == {
        "RUN": {"mnemonic": "RUN", "unit": "", "value": "1", "description": "run"}
    }
    assert metadata[0]["headers"]["other"] == "Free-form metadata"


def test_read_las2_rejects_multiple_data_section_aliases() -> None:
    content = b"""~Version
VERS. 2.0 : version
WRAP. NO : wrap
~Well
WELL. TEST : well
~Curves
DEPT.M : depth
~A
100
~Asc
101
"""
    with pytest.raises(LasParseError, match="LAS 2 file must contain one data section"):
        read_las(content, "example.las")


@pytest.mark.parametrize(
    ("section_headers", "match"),
    [
        (
            "~WELL\nWELL. TEST : well\n~V\nVERS. 2.0 : version\nWRAP. NO : wrap\n~C\nDEPT.M : depth\n~A\n100\n",
            "first LAS 2 section must be ~V",
        ),
        (
            "~V\nVERS. 2.0 : version\nWRAP. NO : wrap\n"
            "~W\nWELL. TEST : well\n~W\nWELL. TEST : duplicate\n"
            "~C\nDEPT.M : depth\n~A\n100\n",
            "Duplicate ~W section",
        ),
        (
            "~V\nVERS. 2.0 : version\nWRAP. NO : wrap\n"
            "~W\nWELL. TEST : well\n~C\nDEPT.M : depth\n"
            "~A\n100\n~O\nlate section\n",
            "~A must be the last section",
        ),
    ],
)
def test_read_las2_rejects_invalid_section_structure(section_headers: str, match: str) -> None:
    with pytest.raises(LasParseError, match=match):
        read_las(section_headers.encode(), "invalid-sections.las")


def test_read_las2_requires_wrap_header() -> None:
    content = b"""~V
VERS. 2.0 : version
~W
WELL. TEST : well
STRT.M 100 : start
STOP.M 100 : stop
STEP.M 0 : step
~C
DEPT.M : depth
~A
100
"""

    with pytest.raises(LasParseError, match="missing required WRAP"):
        read_las(content, "missing-wrap.las")


def test_read_las2_requires_valid_index_curve_mnemonic() -> None:
    content = b"""~V
VERS. 2.0 : version
WRAP. NO : wrap
~W
WELL. TEST : well
STRT.M 100 : start
STOP.M 100 : stop
STEP.M 0 : step
~C
GR.API : gamma
DEPT.M : depth
~A
100 5
"""

    with pytest.raises(LasParseError, match="first curve must be DEPT, DEPTH, TIME, or INDEX"):
        read_las(content, "invalid-index.las")


def test_read_las2_rejects_header_lines_missing_required_delimiters() -> None:
    content = b"""~V
VERS. 2.0 : version
WRAP. NO : wrap
~W
WELL. TEST : well
STRT.M 100 : start
STOP.M 100 : stop
STEP.M 0 : step
NULL. -9999 : null
~C
DEPT.M depth
~A
100
"""

    with pytest.raises(LasParseError, match="Invalid LAS 2 header delimiters"):
        read_las(content, "invalid-header-delimiters.las")


@pytest.mark.parametrize(
    ("start", "stop", "step", "rows", "match"),
    [
        ("99", "101", "1", "100 5\n101 10", "STRT must equal the first index value"),
        ("100", "102", "1", "100 5\n101 10", "STOP must equal the last index value"),
        ("100", "102", "1", "100 5\n102 10", "index difference in row 2 does not match STEP"),
        ("100.5", "101", "1", "100.5 5\n101 10", "divided by STEP must be whole numbers"),
    ],
)
def test_read_las2_validates_well_index_metadata(start: str, stop: str, step: str, rows: str, match: str) -> None:
    content = f"""~V
VERS. 2.0 : version
WRAP. NO : wrap
~W
WELL. TEST : well
STRT.M {start} : start
STOP.M {stop} : stop
STEP.M {step} : step
NULL. -9999 : null
~C
DEPT.M : depth
GR.API : gamma
~A
{rows}
"""

    with pytest.raises(LasParseError, match=match):
        read_las(content.encode(), "invalid-index-metadata.las")


def test_read_las2_allows_irregular_index_when_step_is_zero() -> None:
    content = b"""~V
VERS. 2.0 : version
WRAP. NO : wrap
~W
WELL. TEST : well
STRT.M 100 : start
STOP.M 103 : stop
STEP.M 0 : step
NULL. -9999 : null
~C
DEPT.M : depth
GR.API : gamma
~A
100 5
101 6
103 10
"""

    data, _ = read_las(content, "irregular-index.las")

    assert data[0]["DEPT"].to_list() == [100, 101, 103]


def test_read_las2_rejects_embedded_blank_data_lines() -> None:
    content = b"""~V
VERS. 2.0 : version
WRAP. NO : wrap
~W
WELL. TEST : well
STRT.M 100 : start
STOP.M 100 : stop
STEP.M 0 : step
NULL. -9999 : null
~C
DEPT.M : depth
~A
100

"""

    with pytest.raises(LasParseError, match="Blank lines are not allowed in the LAS 2 data section"):
        read_las(content, "blank-data-line.las")


@pytest.mark.parametrize("value", ["sand", "1e3", "NaN"])
def test_read_las2_rejects_non_decimal_numeric_data(value: str) -> None:
    content = f"""~V
VERS. 2.0 : version
WRAP. NO : wrap
~W
WELL. TEST : well
STRT.M 100 : start
STOP.M 100 : stop
STEP.M 0 : step
NULL. -9999 : null
~C
DEPT.M : depth
~A
{value}
"""

    with pytest.raises(LasParseError, match="LAS 2 data value must be a decimal or integer"):
        read_las(content.encode(), "invalid-number.las")


def test_read_las2_requires_wrapped_index_values_on_their_own_line() -> None:
    content = b"""~V
VERS. 2.0 : version
WRAP. YES : wrap
~W
WELL. TEST : well
~C
DEPT.M : depth
GR.API : gamma
~A
100 5 101 10
"""

    with pytest.raises(LasParseError, match="Wrapped LAS 2 index values must each be on their own line"):
        read_las(content, "invalid-wrapped-index.las")


def test_read_las2_enforces_wrapped_data_line_limit() -> None:
    content = (
        "~V\nVERS. 2.0 : version\nWRAP. YES : wrap\n~W\nWELL. TEST : well\n~C\nDEPT.M : depth\n~A\n" + "1" * 79 + "\n2"
    )

    with pytest.raises(LasParseError, match="Wrapped LAS 2 data lines must not exceed 80 characters"):
        read_las(content.encode(), "long-wrapped-line.las")


def test_read_las2_rejects_incomplete_wrapped_data() -> None:
    content = b"""~V
VERS. 2.0 : version
WRAP. YES : wrap
~W
WELL. TEST : well
~C
DEPT.M : depth
GR.API : gamma
~A
100
"""
    with pytest.raises(LasParseError, match="Wrapped LAS 2 data"):
        read_las(content, "example.las")


def test_read_las2_reports_malformed_curve_header() -> None:
    content = b"""~V
VERS. 2.0 : version
WRAP. NO : wrap
~W
WELL. TEST : well
~C
INVALID CURVE HEADER
~A
100
"""
    with pytest.raises(LasParseError, match="Invalid LAS 2 header delimiters.*INVALID CURVE HEADER"):
        read_las(content, "invalid-curve.las")


def test_read_las_returns_data_and_metadata_for_each_section() -> None:
    content = b"""~Version
VERS. 3.0 : version
WRAP. NO : wrap
DLM. SPACE : delimiter
~Well
WELL. TEST : well
~Log_Definition
DEPT.M : depth
GR.API : gamma
~Log_Data | Log_Definition
100.0 5.0
~Core_Definition
CORT.M : top
POR.frac : porosity
~Core_Data | Core_Definition
101.0 0.2
"""
    data, metadata = read_las(content, "example.las")

    assert [frame.columns for frame in data] == [["DEPT", "GR"], ["CORT", "POR"]]
    assert [frame.row(0) for frame in data] == [(100.0, 5.0), (101.0, 0.2)]
    assert [section["headers"]["well"]["WELL"]["value"] for section in metadata] == ["TEST", "TEST"]
    assert [list(section["curves"]) for section in metadata] == [["DEPT", "GR"], ["CORT", "POR"]]


def test_read_las_raises_format_error_when_no_data_section() -> None:
    with pytest.raises(LasParseError, match="LAS file contains no data sections"):
        read_las(b"~Version\nVERS. 3.0 : version\n~Well\nWELL. TEST : well\n", "empty.las")


def test_read_las_preserves_duplicate_curves_and_supports_case_insensitive_header_lookup() -> None:
    data, metadata = read_las(
        _las3_file("GR.API : Shallow gamma {F}\nGR.API : Deep gamma {F}", "5.5 10.5"),
        "duplicate-curves.las",
    )

    assert data[0].to_dict(as_series=False) == {"GR": [5.5], "GR:1": [10.5]}
    curves = metadata[0]["curves"]
    assert find_header_item(curves, "gr:1") == {
        "mnemonic": "GR",
        "unit": "API",
        "value": "",
        "description": "Deep gamma",
        "format": "F",
    }
    assert find_header_item(curves, "MISSING") is None


@pytest.mark.parametrize(
    ("version", "delimiter", "message"),
    [
        ("broken", "SPACE", "Invalid LAS version: 'broken'"),
        ("4.0", "SPACE", "Unsupported LAS version: '4.0'"),
        ("2.0", "SEMICOLON", "Unsupported LAS delimiter: 'SEMICOLON'"),
        ("3.0", "SEMICOLON", "Unsupported LAS delimiter: 'SEMICOLON'"),
    ],
)
def test_read_las_rejects_invalid_version_or_delimiter(version: str, delimiter: str, message: str) -> None:
    content = _las3_file("DEPTH.M : depth {F}", "100", delimiter).replace(b"vers. 3.0", f"vers. {version}".encode())
    if version == "2.0":
        content = content.replace(b"~Core_Definition\n", b"~Curve\n").replace(
            b"~Core_Data | Core_Definition\n", b"~ASCII\n"
        )

    with pytest.raises(LasParseError, match=message):
        read_las(content, "invalid-version-section.las")


def test_read_las_decodes_legacy_header_text() -> None:
    content = _las3_file("DEPTH.M : depth {F}", "100").replace(b"well. TEST", b'WELL. "Caf\xe9 \x96 1"')

    _, metadata = read_las(content, "windows-1252.las")

    assert metadata[0]["headers"]["well"]["WELL"]["value"] == "Caf\u00e9 \u2013 1"
    assert metadata[0]["headers"]["file"] == "windows-1252.las"
