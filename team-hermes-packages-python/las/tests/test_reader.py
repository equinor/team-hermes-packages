from datetime import date, datetime
from typing import Literal

import polars as pl
import pytest

from team_hermes.las import LasParseError, find_header_item, read_las, write_las_to_stream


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

    [section] = read_las(content.encode())

    assert section["data"].to_dict(as_series=False) == {curve: [100]}
    assert list(section["curves"]) == [curve]


@pytest.mark.parametrize("definition", ["Core_Definition", "Log_Definition_extra"])
def test_read_las_does_not_use_unrelated_definitions(definition: str) -> None:
    content = _las3_file("DEPT.M : depth", "100").replace(b"~Core_Data | Core_Definition", b"~Log_Data")
    content = content.replace(b"~Core_Definition", f"~{definition}".encode())

    with pytest.raises(LasParseError, match="No curve definitions for ~Log_Data"):
        read_las(content)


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
    sections = read_las(content)
    assert [section["data"].row(0) for section in sections] == [(100,), (200,)]
    assert [list(section["curves"]) for section in sections] == [["DEPT"], ["DEPT"]]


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

    [section] = read_las(content)

    assert section["data"].row(0) == (100.0,)


def test_time_only_format_stays_text_with_leading_zeroes() -> None:
    [section] = read_las(_las3_file("DEPTH.M : depth {F}\nTIME. : hour {hh}", '100 "01"\n101 "02"'))

    assert section["data"]["TIME"].to_list() == ["01", "02"]


@pytest.mark.parametrize("format_spec", ["AS", "as8;0ms", "Ahh;0ms"])
def test_array_text_formats_preserve_leading_zeroes_and_nulls(format_spec: str) -> None:
    [section] = read_las(
        _las3_file(
            f"DEPTH.M : depth {{F}}\nCHAN[1]. : first {{{format_spec}}}\nCHAN[2]. : second {{{format_spec}}}",
            '100.0 001 002\n101.0 -9999 "-9999"',
        )
    )

    assert section["data"].rows() == [(100.0, "001", "002"), (101.0, None, "-9999")]
    assert section["curves"]["CHAN[1]"]["format"] == format_spec


@pytest.mark.parametrize("empty_fields", [1, 2])
def test_tab_delimited_empty_fields_before_quoted_text(empty_fields: int) -> None:
    curves = "\n".join(
        ["DEPTH.M : depth {F}", *(f"VALUE{i}. : value {{F}}" for i in range(empty_fields)), "TEXT. : text {S}"]
    )
    [section] = read_las(_las3_file(curves, "100.0" + "\t" * (empty_fields + 1) + '"sand stone"', "TAB"))

    assert section["data"].row(0) == (100.0, *([None] * empty_fields), "sand stone")


@pytest.mark.parametrize(("delimiter", "separator"), [("COMMA", ","), ("TAB", "\t")])
@pytest.mark.parametrize("null_value", ["-9999", "-999.25"])
def test_missing_delimited_values_are_null_without_changing_quoted_text(
    delimiter: str, separator: str, null_value: str
) -> None:
    row = separator.join(["100", "", f'"{null_value}"', ""])
    curves = "DEPTH.M : depth {F}\nMISSING.M : missing {F}\nTEXT. : text {S}\nEMPTY_TEXT. : empty text {S}"
    [section] = read_las(_las3_file(curves, row, delimiter, null_value))

    assert section["data"].row(0) == (100.0, None, null_value, None)


@pytest.mark.parametrize(
    ("format_spec", "values"),
    [
        ("AF;0ms;10ft", [1.25, 2.5]),
        ("A;0ms", [1.25, 2.5]),
        ("AI;0ms", [1, 2]),
        ("AS;0ms", ["001", "002"]),
        ("Ahh;0ms", ["01", "02"]),
    ],
)
def test_array_formats_round_trip_through_writer(format_spec: str, values: list[float] | list[str]) -> None:
    data = pl.DataFrame({"DEPTH": [100.0, 101.0], "CHAN[1]": values, "CHAN[2]": values})
    curves = {"DEPTH": {"unit": "M", "format": "F"}} | {
        f"CHAN[{index}]": {"description": "Array", "format": format_spec} for index in (1, 2)
    }

    content = write_las_to_stream(data, null_value=-9999, curves=curves, dataset_type="core").getvalue()
    [section] = read_las(content.encode())

    for index in (1, 2):
        assert section["data"][f"CHAN[{index}]"].to_list() == values
        assert section["curves"][f"CHAN[{index}]"]["format"] == format_spec


@pytest.mark.parametrize("country", ["CA", "ca"])
@pytest.mark.parametrize("license_number", [None, "0123456"])
def test_writer_completes_canadian_well_headers(country: str, license_number: str | None) -> None:
    well: dict[str, dict[str, str]] = {
        "CTRY": {"value": country},
        "PROV": {"value": "ALBERTA"},
        "UWI": {"value": "100010200304W500"},
    }
    if license_number is not None:
        well["LIC"] = {"value": license_number, "description": "License Number"}

    data = pl.DataFrame({"DEPTH": [100.0]})
    content = write_las_to_stream(data, null_value=-9999, well=well, dataset_type="core").getvalue()
    [section] = read_las(content.encode())
    headers = section["headers"]["well"]

    assert headers["LIC"]["value"] == (license_number or "")
    assert headers["PROV"]["value"] == "ALBERTA"
    assert headers["UWI"]["value"] == "100010200304W500"


@pytest.mark.parametrize("delimiter", ["SPACE", "COMMA", "TAB"])
def test_writer_quotes_scalar_parameter_text_and_preserves_numeric_intervals(
    delimiter: Literal["SPACE", "COMMA", "TAB"],
) -> None:
    separator = {"SPACE": " ", "COMMA": ",", "TAB": "\t"}[delimiter]
    parameters = {
        "CONTR": {"value": "DRILLING CO", "description": "Contractor", "format": "S"},
        "RIG": {"value": "BIG RIG", "description": "Rig"},
        "NOTE": {"value": f'"fine{separator}sand"', "description": "Note", "format": "S"},
        "BRACES": {"value": "A{B}", "description": "Braces", "format": "S"},
        "PIPE": {"value": "A|B", "description": "Pipe"},
        "COMPANY": {"value": f"ACME{separator}Inc", "description": "Company", "format": "S"},
        "PADDED": {"value": " ACME ", "description": "Padded company", "format": "S"},
        "RUN_DEPTH": {"unit": "M", "value": f"100.0{separator}200.0", "description": "Interval", "format": "F"},
        "COUNTS": {"value": f"1{separator}2", "description": "Counts"},
    }

    content = write_las_to_stream(
        pl.DataFrame({"DEPTH": [100.0]}),
        null_value=-9999,
        parameters=parameters,
        delimiter=delimiter,
        dataset_type="core",
    ).getvalue()
    [section] = read_las(content.encode())

    written = section["headers"].get("Core_Parameter")
    assert isinstance(written, dict)
    assert {name: item["value"] for name, item in written.items()} == {
        "CONTR": '"DRILLING CO"' if delimiter == "SPACE" else "DRILLING CO",
        "RIG": '"BIG RIG"' if delimiter == "SPACE" else "BIG RIG",
        "NOTE": f'"fine{separator}sand"',
        "BRACES": '"A{B}"',
        "PIPE": '"A|B"',
        "COMPANY": f'"ACME{separator}Inc"',
        "PADDED": '" ACME "',
        "RUN_DEPTH": f"100.0{separator}200.0",
        "COUNTS": f"1{separator}2",
    }
    assert written["BRACES"]["format"] == "S"
    assert "association" not in written["PIPE"]


def test_unquoted_string_can_contain_a_single_double_quote() -> None:
    [section] = read_las(_las3_file("DEPTH.M : depth {F}\nREMARKS. : size {S}", '100 3"\n101 2"'))

    assert section["data"]["REMARKS"].to_list() == ['3"', '2"']


@pytest.mark.parametrize(
    ("delimiter", "row", "expected"),
    [
        ("SPACE", '100   "fine   sand"', (100, "fine   sand")),
        ("COMMA", "100,", (100, None)),
        ("TAB", "100\t", (100, None)),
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
    [section] = read_las(content.encode())
    assert section["data"].row(0) == expected


def test_tab_only_row_contains_missing_values() -> None:
    [section] = read_las(_las3_file("A. : sample {S}\nB. : reading {F}", "\t", "TAB"))
    assert section["data"].row(0) == (None, None)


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
        read_las(content)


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
    [section] = read_las(_las3_file("DEPTH.M : depth {F}\nID. : identifier {s8}", rows, delimiter))

    assert section["data"].schema["ID"] == pl.String
    assert section["data"]["ID"].to_list() == ids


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
    [section] = read_las(_las3_file(curves, rows, delimiter, null_value))

    assert section["data"].rows() == [
        (100, None, null_value, None),
        (101, 0.2, "00123", f"fine{separator}sand"),
        (102, 0.3, "00042", "0.001"),
    ]


def test_single_string_column_can_contain_only_missing_values() -> None:
    [section] = read_las(_las3_file("NOTE. : note {S}", "-9999"))

    assert section["data"].schema["NOTE"] == pl.String
    assert section["data"].rows() == [(None,)]


def test_inferred_string_column_uses_the_entire_section() -> None:
    rows = "\n".join(["-9999", *["1"] * 999, "sand"])

    [section] = read_las(_las3_file("REMARKS. : remarks", rows))

    assert section["data"].schema["REMARKS"] == pl.String
    assert section["data"]["REMARKS"][0] is None
    assert section["data"]["REMARKS"][-1] == "sand"


def test_null_marker_is_null_in_every_column() -> None:
    curves = "DEPTH.M : depth {F}\nPOR.% : porosity {F}\nCOUNT. : count {I}\nNOTE. : note {S}\nRAW. : raw"
    rows = '100 2.65 7 "-999.25" 1.5\n101 -999.250 -999.25 -999.25 -999.25'

    [section] = read_las(_las3_file(curves, rows, null_value="-999.25"))

    assert section["data"].rows() == [(100.0, 2.65, 7, "-999.25", 1.5), (101.0, None, None, None, None)]


def test_declared_format_sets_column_type() -> None:
    curves = "\n".join(
        [
            "DEPTH.M : depth {F}",
            "COUNT. : count {I}",
            "ID. : identifier {S}",
            "NORWAY. : day first {DD/MM/YYYY}",
            "USA. : month first {MM/DD/YYYY}",
            "SAMPLED. : sampled {D-MMM-YYYY hh:mm}",
        ]
    )
    rows = '100 7 00042 "03/04/2025" "03/04/2025" "4-MAR-2025 12:30"'

    [section] = read_las(_las3_file(curves, rows))

    assert section["data"].schema == pl.Schema(
        {
            "DEPTH": pl.Float64,
            "COUNT": pl.Int64,
            "ID": pl.String,
            "NORWAY": pl.Date,
            "USA": pl.Date,
            "SAMPLED": pl.Datetime("us"),
        }
    )
    assert section["data"].row(0) == (
        100.0,
        7,
        "00042",
        date(2025, 4, 3),
        date(2025, 3, 4),
        datetime(2025, 3, 4, 12, 30),
    )


@pytest.mark.parametrize(
    ("curve", "value"),
    [
        ("COUNT. : count {I}", "1.5"),
        ("VALUE. : value {F}", "high"),
        ("DATE. : date {DD/MM/YYYY}", '"2025-03-04"'),
        ("DATE. : date {MM/DD/YYYY}", '"25/12/2025"'),
        ("DATE. : date {MM/DD/YYYY}", '"03/04/25"'),
    ],
)
def test_rejects_values_that_do_not_match_the_declared_format(curve: str, value: str) -> None:
    with pytest.raises(LasParseError, match=f"Invalid value .* in LAS column '{curve.split('.')[0]}'"):
        read_las(_las3_file(f"DEPTH.M : depth {{F}}\n{curve}", f"100 {value}"))


def test_datetime_definition_preserves_description_format_and_association() -> None:
    content = _las3_file(
        "DEPTH.M : depth {F}\nTIME. : Recording time {DD/MM/YYYY hh:mm:ss} | RUN[1]",
        '100.0 "03/12/2026 12:34:56"',
    )
    [section] = read_las(content)

    assert section["data"].row(0) == (100.0, datetime(2026, 12, 3, 12, 34, 56))
    assert section["curves"]["TIME"] == {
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

    [section] = read_las(content)

    parameters = section["headers"].get("Core_Parameter")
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
    [("NO", "100 -999.25\n101 10"), ("YES", "100\n-999.25\n101\n10")],
)
def test_read_las2_with_optional_wrapping_preserves_metadata_and_reads_null_as_null(wrap: str, rows: str) -> None:
    content = f"""~V
VERS. 2.0 : version
WRAP. {wrap} : wrap
~W
WELL. TEST : well
STRT.M 100 : start
STOP.M 101 : stop
STEP.M 1 : step
NULL. -999.25 : null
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
    [section] = read_las(content.encode())
    assert section["data"].columns == ["DEPT", "GR"]
    assert section["data"].rows() == [(100.0, None), (101.0, 10.0)]
    assert section["headers"]["well"]["WELL"]["value"] == "TEST"
    assert section["headers"]["other"] == "Free-form metadata"
    assert section["curves"]["GR"] == {
        "mnemonic": "GR",
        "unit": "API",
        "value": "",
        "description": "Gamma {S} | original description",
    }


@pytest.mark.parametrize(
    ("rows", "count"),
    [
        ("100 1\n2 101 3 4", 2),
        ("100 1 2 101\n3 4", 4),
        ("100,1,2", 1),
    ],
)
def test_read_las2_rejects_mismatched_unwrapped_row_lengths(rows: str, count: int) -> None:
    content = f"""~Version
VERS. 2.0 : version
WRAP. NO : wrap
DLM. COMMA : ignored in LAS 2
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
        read_las(content.encode())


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
    [section] = read_las(content.encode())
    assert section["data"].columns == ["DEPT", "GR"]
    assert section["data"].rows() == [(100.0, 5.0), (101.0, 10.0)]
    assert list(section["curves"]) == ["DEPT", "GR"]
    assert section["headers"]["version"]["VERS"]["value"] == "2.0"
    assert section["headers"]["well"]["WELL"]["value"] == "TEST"
    assert section["headers"].get("Parameters") == {
        "RUN": {"mnemonic": "RUN", "unit": "", "value": "1", "description": "run"}
    }
    assert section["headers"]["other"] == "Free-form metadata"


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
        read_las(content)


@pytest.mark.parametrize("version", ["1.2", "2.0"])
def test_legacy_log_reads_samples_without_certifying_the_index(version: str) -> None:
    content = f"""~V
VERS. {version} : version
~W
WELL. FIELD:WEST : well
STOP.M 110 : stale stop
~C
MD.M : measured depth
GR.API : gamma
~A
100 5

# acquisition resumed
101.5   4.2
"""
    [section] = read_las(content.encode())
    assert section["data"].rows() == [(100.0, 5.0), (101.5, 4.2)]
    assert section["headers"]["well"]["WELL"]["value"] == "FIELD:WEST"
    assert section["headers"]["well"]["STOP"]["value"] == "110"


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

    [section] = read_las(content)

    assert section["data"]["DEPT"].to_list() == [100, 101, 103]


@pytest.mark.parametrize("value", ["sand", '"10"'])
def test_read_las2_rejects_non_numeric_data(value: str) -> None:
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

    with pytest.raises(LasParseError, match="Invalid LAS 2 number"):
        read_las(content.encode())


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
    with pytest.raises(LasParseError, match="WRAP=YES data row 1 has 1 values; expected 2"):
        read_las(content)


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
    with pytest.raises(LasParseError, match="Could not parse LAS 2.*INVALID CURVE HEADER"):
        read_las(content)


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
    sections = read_las(content)

    assert [section["data"].columns for section in sections] == [["DEPT", "GR"], ["CORT", "POR"]]
    assert [section["data"].row(0) for section in sections] == [(100.0, 5.0), (101.0, 0.2)]
    assert [section["headers"]["well"]["WELL"]["value"] for section in sections] == ["TEST", "TEST"]
    assert [list(section["curves"]) for section in sections] == [["DEPT", "GR"], ["CORT", "POR"]]


def test_read_las_raises_format_error_when_no_data_section() -> None:
    with pytest.raises(LasParseError, match="LAS file contains no data sections"):
        read_las(b"~Version\nVERS. 3.0 : version\n~Well\nWELL. TEST : well\n")


def test_read_las_preserves_duplicate_curves_and_supports_case_insensitive_header_lookup() -> None:
    [section] = read_las(_las3_file("GR.API : Shallow gamma {F}\nGR.API : Deep gamma {F}", "5.5 10.5"))

    assert section["data"].to_dict(as_series=False) == {"GR": [5.5], "GR:1": [10.5]}
    curves = section["curves"]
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
        ("3.0", "SEMICOLON", "Unsupported LAS delimiter: 'SEMICOLON'"),
    ],
)
def test_read_las_rejects_invalid_version_or_delimiter(version: str, delimiter: str, message: str) -> None:
    content = _las3_file("DEPTH.M : depth {F}", "100", delimiter).replace(b"vers. 3.0", f"vers. {version}".encode())
    with pytest.raises(LasParseError, match=message):
        read_las(content)


def test_read_las_decodes_legacy_header_text() -> None:
    content = _las3_file("DEPTH.M : depth {F}", "100").replace(b"well. TEST", b'WELL. "Caf\xe9 \x96 1"')

    [section] = read_las(content, "windows-1252.las")

    assert section["headers"]["well"]["WELL"]["value"] == "Caf\u00e9 \u2013 1"
    assert section["headers"]["file"] == "windows-1252.las"
