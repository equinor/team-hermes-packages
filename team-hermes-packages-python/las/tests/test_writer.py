from decimal import Decimal
from typing import Literal

import lasio
import pytest

from team_hermes.las import read_las
from team_hermes.las.writer import (
    _compute_step,
    _format_data_value,
    _normalize_null_values,
    write_las_to_stream,
)

NULL_VALUE = -9999.0


class TestComputeStep:
    def test_returns_zero_for_irregular_index(self) -> None:
        # Core plug depths are never evenly spaced; LAS 3.0 requires STEP = 0 in that case
        assert _compute_step([2328.0, 2328.35, 2328.65, 2329.0]) == 0.0

    def test_returns_increment_for_regular_index(self) -> None:
        assert _compute_step([100.0, 100.1, 100.2, 100.3]) == Decimal("0.1")

    def test_returns_zero_for_small_but_real_increment_changes(self) -> None:
        assert _compute_step([100.0, 100.1, 100.2000000005]) == 0

    def test_returns_zero_for_fewer_than_two_rows(self) -> None:
        assert _compute_step([100.0]) == 0.0
        assert _compute_step([]) == 0.0


def _minimal_las(depths: list[float]) -> lasio.LASFile:
    las = lasio.LASFile()
    las.well["NULL"].value = NULL_VALUE
    las.append_curve("DEPTH", depths, unit="m", descr="Depth")
    las.append_curve("PHIT", [0.1, float("nan"), 0.3, 0.4][: len(depths)], unit="v/v", descr="Porosity")
    return las


_FLOAT_EXACT_INTEGER_LIMIT = 2**53


class TestNormalizeNullValues:
    def test_compares_large_integers_exactly(self) -> None:
        line = f"{_FLOAT_EXACT_INTEGER_LIMIT - 1} {_FLOAT_EXACT_INTEGER_LIMIT} {_FLOAT_EXACT_INTEGER_LIMIT + 1} nan"

        normalized = _normalize_null_values(line, _FLOAT_EXACT_INTEGER_LIMIT)

        assert normalized.split() == [
            str(_FLOAT_EXACT_INTEGER_LIMIT - 1),
            str(_FLOAT_EXACT_INTEGER_LIMIT),
            str(_FLOAT_EXACT_INTEGER_LIMIT + 1),
            str(_FLOAT_EXACT_INTEGER_LIMIT),
        ]

    def test_treats_equal_decimal_spellings_as_null(self) -> None:
        assert _normalize_null_values("-9999.00 -9.999E3 -9998.5", -9999).split() == ["-9999", "-9999", "-9998.5"]


class TestWriteLasToStream:
    def test_writes_las2_and_preserves_other_section(self) -> None:
        las = _minimal_las([100.0, 101.0])
        las.other = "Free-form metadata"
        content = write_las_to_stream(las, null_value=NULL_VALUE, version="2.0").getvalue()
        assert "VERS.   2.0" in content
        assert "~Other" in content
        data, metadata = read_las(content.encode(), "log.las")
        assert data[0].row(1) == (101.0, float(NULL_VALUE))
        assert metadata[0]["headers"]["other"] == "Free-form metadata"

    @pytest.mark.parametrize("delimiter", ["COMMA", "TAB"])
    def test_las2_export_declares_space_delimiter_without_mutating_input(self, delimiter: str) -> None:
        las = _minimal_las([100.0, 101.0])
        las.version["DLM"] = lasio.HeaderItem("DLM", value=delimiter)

        content = write_las_to_stream(las, null_value=NULL_VALUE, version="2.0").getvalue()
        data, metadata = read_las(content.encode(), "las2-delimiter.las")

        assert metadata[0]["headers"]["version"]["DLM"]["value"] == "SPACE"
        assert data[0].rows() == [(100.0, 0.1), (101.0, NULL_VALUE)]
        assert las.version["DLM"].value == delimiter

    def test_core_export_round_trips_core_data(self) -> None:
        content = write_las_to_stream(
            _minimal_las([100.0, 100.5, 101.0, 101.5]), null_value=NULL_VALUE, dataset_type="core"
        ).getvalue()

        assert content.index("~Core_Parameter") < content.index("~Core_Definition") < content.index("~Core_Data")
        assert "~Core_Data | Core_Definition" in content
        data, metadata = read_las(content.encode(), "core.las")
        assert data[0].columns == ["DEPTH", "PHIT"]
        assert data[0]["PHIT"].to_list() == [0.1, NULL_VALUE, 0.3, 0.4]
        assert metadata[0]["curves"]["PHIT"]["unit"] == "v/v"

    def test_core_export_quotes_well_values_and_writes_decimal_nulls(self) -> None:
        las = _minimal_las([100.0, 101.0])
        las.well["COMP"].value = "Equinor Energy"
        las.well["WELL"].value = "TEST 1/2-3"

        content = write_las_to_stream(las, null_value=NULL_VALUE, dataset_type="core").getvalue()

        headers = {
            item["name"]: item["value"]
            for line in content.splitlines()
            if line.startswith(("COMP.", "WELL.", "NULL."))
            for item in [lasio.reader.read_header_line(line)]
        }
        assert headers == {"NULL": "-9999.0", "COMP": '"Equinor Energy"', "WELL": '"TEST 1/2-3"'}
        assert content.split("~Core_Data", 1)[1].splitlines()[2].split() == ["101.0", "-9999.0"]
        assert las.well["COMP"].value == "Equinor Energy"
        assert las.well["WELL"].value == "TEST 1/2-3"

        _, metadata = read_las(content.encode(), "core.las")
        well = metadata[0]["headers"]["well"]
        assert well["COMP"]["value"] == "Equinor Energy"
        assert well["WELL"]["value"] == "TEST 1/2-3"

    @pytest.mark.parametrize("value", ["A|B", "A{B}", "A}B"])
    def test_core_export_quotes_reserved_well_value_characters(self, value: str) -> None:
        las = _minimal_las([100.0])
        las.well["WELL"].value = value

        content = write_las_to_stream(las, null_value=NULL_VALUE, dataset_type="core").getvalue()
        _, metadata = read_las(content.encode(), "reserved-well-value.las")

        assert metadata[0]["headers"]["well"]["WELL"]["value"] == value

    def test_core_export_adds_required_coordinate_headers(self) -> None:
        content = write_las_to_stream(_minimal_las([100.0]), null_value=NULL_VALUE, dataset_type="core").getvalue()

        assert all(f"{mnemonic}." in content for mnemonic in ("LATI", "LONG", "GDAT"))

    def test_core_export_supports_non_numeric_first_column(self) -> None:
        las = lasio.LASFile()
        las.well["NULL"].value = NULL_VALUE
        las.append_curve("SAMPLE", ["Alpha", "Bravo"], descr="Sample {S}")
        las.append_curve("VALUE", [1.0, 2.0], descr="Value {F}")

        content = write_las_to_stream(las, null_value=NULL_VALUE, dataset_type="core").getvalue()
        data, _ = read_las(content.encode(), "core-text.las")
        well_values = {
            item["name"]: item["value"]
            for line in content.splitlines()
            if line.startswith(("STRT.", "STOP."))
            for item in [lasio.reader.read_header_line(line)]
        }

        assert data[0].rows() == [("Alpha", 1.0), ("Bravo", 2.0)]
        assert {key: Decimal(value) for key, value in well_values.items()} == {
            "STRT": Decimal(str(NULL_VALUE)),
            "STOP": Decimal(str(NULL_VALUE)),
        }

    def test_writes_literal_string_values_that_match_null_tokens(self) -> None:
        las = _minimal_las([100.0, 101.0])
        las.append_curve("TEXT", ["-9999", "NaN"], descr="Text {S}")

        content = write_las_to_stream(las, null_value=NULL_VALUE, dataset_type="core").getvalue()
        data, _ = read_las(content.encode(), "literal-null-text.las")

        assert data[0]["TEXT"].to_list() == ["-9999", "NaN"]

    def test_writes_a_single_quote_character_in_space_delimited_text(self) -> None:
        las = _minimal_las([100.0, 101.0])
        las.append_curve("SIZE", ['3"', '2"'], descr="Size {S}")

        content = write_las_to_stream(las, null_value=NULL_VALUE, dataset_type="core").getvalue()
        data, _ = read_las(content.encode(), "single-quote.las")

        assert data[0]["SIZE"].to_list() == ['3"', '2"']

    def test_rejects_double_quotes_in_las3_well_values(self) -> None:
        las = _minimal_las([100.0])
        las.well["WELL"].value = 'a "quoted" well'

        with pytest.raises(ValueError, match="well header WELL contains unsupported double quotes"):
            write_las_to_stream(las, null_value=NULL_VALUE, dataset_type="core")

    @pytest.mark.parametrize("line_break", ["\n", "\r", "\u2028"])
    def test_rejects_line_breaks_in_las3_well_values(self, line_break: str) -> None:
        las = _minimal_las([100.0])
        las.well["WELL"].value = f"a{line_break}b"

        with pytest.raises(ValueError, match="well header WELL cannot contain line breaks"):
            write_las_to_stream(las, null_value=NULL_VALUE, dataset_type="core")

    def test_rejects_nonempty_other_section(self) -> None:
        las = _minimal_las([100.0])
        las.other = "Important metadata"
        with pytest.raises(ValueError, match="~Other"):
            write_las_to_stream(las, null_value=NULL_VALUE, dataset_type="core")

    def test_rejects_a_null_value_that_differs_from_the_header(self) -> None:
        with pytest.raises(ValueError, match="null value must match"):
            write_las_to_stream(_minimal_las([100.0]), null_value=-1)

    def test_accepts_a_large_integer_null_value_matching_the_header(self) -> None:
        las = _minimal_las([100.0])
        las.well["NULL"].value = _FLOAT_EXACT_INTEGER_LIMIT + 1

        content = write_las_to_stream(las, null_value=_FLOAT_EXACT_INTEGER_LIMIT + 1, version="2.0").getvalue()

        assert f"NULL. {_FLOAT_EXACT_INTEGER_LIMIT + 1}" in content

    @pytest.mark.parametrize("null_value", [_FLOAT_EXACT_INTEGER_LIMIT, _FLOAT_EXACT_INTEGER_LIMIT + 2])
    def test_rejects_adjacent_large_integer_null_values(self, null_value: int) -> None:
        las = _minimal_las([100.0])
        las.well["NULL"].value = _FLOAT_EXACT_INTEGER_LIMIT + 1

        with pytest.raises(ValueError, match="null value must match"):
            write_las_to_stream(las, null_value=null_value, version="2.0")

    def test_writes_step_zero_for_irregular_index(self) -> None:
        content = write_las_to_stream(
            _minimal_las([2328.0, 2328.35, 2328.65, 2329.0]), null_value=NULL_VALUE
        ).getvalue()

        _, metadata = read_las(content.encode(), "irregular.las")
        assert Decimal(metadata[0]["headers"]["well"]["STEP"]["value"]) == 0

    def test_writes_constant_step_for_regular_index(self) -> None:
        content = write_las_to_stream(_minimal_las([100.0, 100.5, 101.0, 101.5]), null_value=NULL_VALUE).getvalue()

        _, metadata = read_las(content.encode(), "regular.las")
        assert Decimal(metadata[0]["headers"]["well"]["STEP"]["value"]) == Decimal("0.5")

    def test_writes_start_and_stop_of_index(self) -> None:
        content = write_las_to_stream(_minimal_las([100.0, 100.5, 101.0, 101.5]), null_value=NULL_VALUE).getvalue()

        _, metadata = read_las(content.encode(), "log.las")
        assert Decimal(metadata[0]["headers"]["well"]["STRT"]["value"]) == Decimal("100.0")
        assert Decimal(metadata[0]["headers"]["well"]["STOP"]["value"]) == Decimal("101.5")

    def test_converts_output_to_las3(self) -> None:
        content = write_las_to_stream(_minimal_las([100.0, 100.5, 101.0, 101.5]), null_value=NULL_VALUE).getvalue()

        assert "VERS.   3.0 : CWLS log ASCII Standard -VERSION 3.0" in content
        assert "DLM . SPACE : Column Data Section Delimiter" in content
        assert "~Parameter" in content
        assert "~Params" not in content
        assert "~Other" not in content
        assert content.index("~Parameter") < content.index("~Curve") < content.index("~ASCII")

    def test_writes_curves_and_data_rows_with_normalized_nulls(self) -> None:
        content = write_las_to_stream(_minimal_las([100.0, 100.5, 101.0, 101.5]), null_value=NULL_VALUE).getvalue()

        curve_section, data_section = content.split("~Curve Information")[1].split("~ASCII")
        assert "DEPTH.m    : Depth" in curve_section
        assert "PHIT .v/v  : Porosity" in curve_section
        rows = [line.split() for line in data_section.splitlines()[1:] if line.strip()]
        assert rows == [
            ["100.0", "0.1"],
            ["100.5", str(NULL_VALUE)],
            ["101.0", "0.3"],
            ["101.5", "0.4"],
        ]

    @pytest.mark.parametrize("version", ["2.0", "3.0"])
    def test_preserves_numeric_values_and_index_header_precision(self, version: Literal["2.0", "3.0"]) -> None:
        depths = [100.123456, 100.123457]
        porosity = [0.12345678901234567, 1e-10]
        las = lasio.LASFile()
        las.well["NULL"].value = NULL_VALUE
        las.append_curve("DEPTH", depths, unit="m", descr="Depth {F}")
        las.append_curve("PHIT", porosity, unit="v/v", descr="Porosity {F}")

        content = write_las_to_stream(las, null_value=NULL_VALUE, version=version).getvalue()
        data, metadata = read_las(content.encode(), "precise.las")

        assert data[0].rows() == list(zip(depths, porosity, strict=True))
        well = metadata[0]["headers"]["well"]
        assert Decimal(well["STRT"]["value"]) == Decimal(str(depths[0]))
        assert Decimal(well["STOP"]["value"]) == Decimal(str(depths[-1]))
        assert Decimal(well["STEP"]["value"]) == Decimal("0.000001")

    @pytest.mark.parametrize("declared_string_format", [False, True])
    def test_formats_mixed_values_and_quotes_raw_text(self, declared_string_format: bool) -> None:
        las = lasio.LASFile()
        las.well["NULL"].value = -9999
        las.append_curve("DEPTH", [100.123456, 100.123457], unit="m", descr="Depth {F}")
        las.append_curve("VALUE", [1, 1e-10], descr="Value {F}")
        las.append_curve("MISSING", [None, None], descr="Missing {F}")
        texts = ["fine sand", "coarse rock"]
        las.append_curve("NAME", texts, descr="Name {S}" if declared_string_format else "Name")

        content = write_las_to_stream(las, null_value=-9999, dataset_type="core").getvalue()
        data, metadata = read_las(content.encode(), "mixed.las")
        rows = content.split("~Core_Data", 1)[1].splitlines()[1:]

        assert [row.split()[:3] for row in rows] == [
            ["100.123456", "1.0", "-9999.0"],
            ["100.123457", "0.0000000001", "-9999.0"],
        ]
        assert data[0]["NAME"].to_list() == texts
        assert data[0]["VALUE"].to_list() == [1, 1e-10]
        assert metadata[0]["curves"]["NAME"]["format"] == "S"

    @pytest.mark.parametrize("text", ['a "quoted" rock', '"a ""quoted"" rock"'])
    def test_rejects_strings_with_embedded_quotes(self, text: str) -> None:
        las = _minimal_las([100.0])
        las.append_curve("NAME", [text], descr="Name {S}")

        with pytest.raises(ValueError, match="cannot be represented with SPACE delimiters"):
            write_las_to_stream(las, null_value=NULL_VALUE, dataset_type="core")

    @pytest.mark.parametrize(
        ("format_spec", "value", "expected"),
        [
            ("F10.4", 12.45, "   12.4500"),
            ("F7.2", -12.5, " -12.50"),
            ("I5", 42, "   42"),
            ("I5", -42, "  -42"),
            ("E0.00E+00", 12300000, "1.23E+07"),
            ("E0.00E+00", -0.00123, "-1.23E-03"),
            ("E00.000E+00", 12340000, "12.340E+06"),
            ("E0.00E+00", 0, "0.00E+00"),
            ("S5", "ABC", '"ABC  "'),
            ("S8", None, " -9999.0"),
        ],
    )
    def test_formats_explicit_widths_and_exponents(self, format_spec: str, value: object, expected: str) -> None:
        assert _format_data_value(value, format_spec, Decimal("-9999")) == expected

    @pytest.mark.parametrize(
        ("format_spec", "value"),
        [
            ("F4.2", 12.3),
            ("F3.2", 0.1),
            ("I2", -42),
            ("I0", 1),
            ("E0.00E+00", 1.234),
            ("E0.00E+00", 1e100),
            ("S2", "ABC"),
            ("S0", "A"),
            ("S5", None),
        ],
    )
    def test_rejects_values_that_do_not_fit_declared_formats(self, format_spec: str, value: object) -> None:
        with pytest.raises(ValueError):
            _format_data_value(value, format_spec, Decimal("-9999"))

    def test_writes_declared_widths_and_exponential_format(self) -> None:
        las = _minimal_las([100.0])
        las.append_curve("FLOAT", [12.45], descr="Float {F10.4}")
        las.append_curve("COUNT", [42], descr="Count {I5}")
        las.append_curve("EXP", [12300000], descr="Exponential {E0.00E+00}")

        content = write_las_to_stream(las, null_value=NULL_VALUE, dataset_type="core").getvalue()
        assert content.splitlines()[-1] == "100.0 0.1    12.4500    42 1.23E+07"
        data, _ = read_las(content.encode(), "formats.las")
        assert data[0].row(0) == (100.0, 0.1, 12.45, 42, 12300000.0)

    @pytest.mark.parametrize(
        "index",
        [
            [100.0, 101.0, 100.5],
            [100.0, 100.0],
            [100.0, -9999.0],
            [100.0, float("nan")],
            [100.0, float("inf")],
        ],
    )
    def test_rejects_invalid_las3_log_indexes(self, index: list[float]) -> None:
        with pytest.raises(ValueError, match="LAS 3 log index"):
            write_las_to_stream(_minimal_las(index), null_value=NULL_VALUE, dataset_type="log")

    def test_accepts_decreasing_las3_log_index(self) -> None:
        content = write_las_to_stream(_minimal_las([101.0, 100.5, 100.0]), null_value=NULL_VALUE).getvalue()
        data, metadata = read_las(content.encode(), "descending.las")
        assert data[0]["DEPTH"].to_list() == [101.0, 100.5, 100.0]
        assert Decimal(metadata[0]["headers"]["well"]["STEP"]["value"]) == Decimal("-0.5")

    def test_rejects_empty_las3_log_index(self) -> None:
        with pytest.raises(ValueError, match="LAS 3 log index"):
            write_las_to_stream(_minimal_las([]), null_value=NULL_VALUE)

    def test_core_index_may_be_non_monotonic(self) -> None:
        content = write_las_to_stream(
            _minimal_las([100.0, 101.0, 100.5]), null_value=NULL_VALUE, dataset_type="core"
        ).getvalue()
        data, _ = read_las(content.encode(), "core.las")
        assert data[0]["DEPTH"].to_list() == [100.0, 101.0, 100.5]

    @pytest.mark.parametrize("delimiter", ["COMMA", "TAB"])
    @pytest.mark.parametrize("dataset_type", ["log", "core"])
    def test_declared_delimiter_matches_emitted_data(
        self, delimiter: str, dataset_type: Literal["log", "core"]
    ) -> None:
        las = _minimal_las([100.0, 101.0])
        las.version["DLM"] = lasio.HeaderItem("DLM", value=delimiter)

        content = write_las_to_stream(las, null_value=NULL_VALUE, dataset_type=dataset_type).getvalue()
        data, metadata = read_las(content.encode(), "delimiter.las")

        assert metadata[0]["headers"]["version"]["DLM"]["value"] == "SPACE"
        assert data[0].rows() == [(100.0, 0.1), (101.0, NULL_VALUE)]
        assert las.version["DLM"].value == delimiter

    def test_comma_delimiter_preserves_scalar_well_and_version_values(self) -> None:
        las = _minimal_las([100.0])
        las.version["DLM"] = lasio.HeaderItem("DLM", value="COMMA")
        las.version["PROG"] = lasio.HeaderItem("PROG", value="ACME,Inc", descr="Program")
        las.well["COMP"].value = "ACME,Inc"
        las.curves[0].descr = "Depth | RUN[1],RUN[2]"

        content = write_las_to_stream(las, null_value=NULL_VALUE, dataset_type="core").getvalue()
        _, metadata = read_las(content.encode(), "comma-values.las")

        assert metadata[0]["headers"]["well"]["COMP"]["value"] == "ACME,Inc"
        assert metadata[0]["headers"]["version"]["PROG"]["value"] == "ACME,Inc"
        assert "Depth {F} | RUN[1] RUN[2]" in content

    def test_converts_parameter_values_and_associations_to_output_delimiter(self) -> None:
        las = _minimal_las([100.0, 101.0])
        las.version["DLM"] = lasio.HeaderItem("DLM", value="COMMA")
        las.params.append(
            lasio.HeaderItem(
                mnemonic="RUN_DEPTH[1]",
                unit="m",
                value="100.0,200.0",
                descr="depth interval {F} | RUN[1],RUN[2]",
            )
        )

        content = write_las_to_stream(las, null_value=NULL_VALUE, dataset_type="core").getvalue()

        assert "RUN_DEPTH[1].m 100.0 200.0 : depth interval {F} | RUN[1] RUN[2]" in content

    def test_preserves_explicit_exponential_and_integer_formats(self) -> None:
        las = _minimal_las([100.0])
        las.append_curve("SMALL", [1e-10], descr="Small {E}")
        las.append_curve("COUNT", [42], descr="Count {I}")

        content = write_las_to_stream(las, null_value=NULL_VALUE).getvalue()

        assert content.splitlines()[-1].split()[-2:] == ["1.0E-10", "42"]

    @pytest.mark.parametrize("version", ["2.0", "3.0"])
    def test_rejects_integer_values_at_float64_precision_limit(self, version: Literal["2.0", "3.0"]) -> None:
        las = _minimal_las([100.0])
        las.append_curve("IDENTIFIER", [9007199254740993], descr="Identifier {I}")
        las.append_curve("LARGE", [9007199254740993], descr="Large {F}")

        with pytest.raises(ValueError, match="safe float64 integer limit"):
            write_las_to_stream(las, null_value=NULL_VALUE, version=version)

    def test_las2_export_rejects_mismatched_curve_lengths(self) -> None:
        las = _minimal_las([100.0, 101.0])
        las.append_curve("GR", [1.0], descr="Gamma")

        with pytest.raises(ValueError, match=r"LAS 2 curves must have matching data lengths:.*GR=1"):
            write_las_to_stream(las, null_value=NULL_VALUE, version="2.0")

    def test_rejects_explicit_numeric_format_that_would_lose_data(self) -> None:
        las = _minimal_las([100.0])
        las.append_curve("PRECISE", [0.1234], descr="Precise {F8.2}")

        with pytest.raises(ValueError, match="would lose precision under format F8.2"):
            write_las_to_stream(las, null_value=NULL_VALUE)
