import re
from datetime import date, time
from decimal import Decimal
from io import StringIO
from typing import Literal

import lasio
import polars as pl
import pytest

from team_hermes.las import LasWriteError, read_las, write_las_to_stream

NULL_VALUE = -9999.0
CURVES = {"DEPTH": {"unit": "m", "description": "Depth"}, "PHIT": {"unit": "v/v", "description": "Porosity"}}


def _data(depths: list[float]) -> pl.DataFrame:
    porosity = [0.1, float("nan"), 0.3, 0.4][: len(depths)]
    return pl.DataFrame({"DEPTH": depths, "PHIT": porosity}, schema={"DEPTH": pl.Float64, "PHIT": pl.Float64})


def _with_column(data: pl.DataFrame, name: str, values: list[object]) -> pl.DataFrame:
    return data.with_columns(pl.Series(name, values))


class TestWriteLasToStream:
    def test_las2_stream_is_readable_by_lasio_and_preserves_other_section(self) -> None:
        with write_las_to_stream(
            _data([100.0, 101.0]), null_value=-123.25, curves=CURVES, other="Free-form metadata", version="2.0"
        ) as stream:
            content = stream.read()
            parsed = lasio.read(StringIO(content), null_policy="none")

        sections = [
            line.lstrip().split(maxsplit=1)[0].upper()
            for line in content.splitlines()
            if line.lstrip().startswith("~")
        ]
        assert [section[1:2] for section in sections] == ["V", "W", "C", "P", "O", "A"]
        assert sections[-1].startswith("~ASCII")
        assert parsed.version["VERS"].value == 2.0
        assert parsed.well["NULL"].value == -123.25
        assert parsed.keys() == ["DEPTH", "PHIT"]
        assert parsed.data.tolist() == [[100.0, 0.1], [101.0, -123.25]]
        assert parsed.other.strip() == "Free-form metadata"

    def test_las2_export_rejects_core_dataset(self) -> None:
        with pytest.raises(LasWriteError, match="LAS 2 cannot represent a LAS 3 Core data set"):
            write_las_to_stream(_data([100.0]), null_value=NULL_VALUE, version="2.0", dataset_type="core")

    def test_las2_export_always_uses_spaces(self) -> None:
        content = write_las_to_stream(
            _data([100.0, 101.0]), null_value=NULL_VALUE, curves=CURVES, delimiter="COMMA", version="2.0"
        ).getvalue()
        [section] = read_las(content.encode())

        assert "DLM" not in section["headers"]["version"]
        assert content.split("~ASCII", 1)[1].splitlines()[1] == "100.0 0.1"
        assert section["data"].rows() == [(100.0, 0.1), (101.0, None)]

    def test_core_export_round_trips_core_data(self) -> None:
        content = write_las_to_stream(
            _data([100.0, 100.5, 101.0, 101.5]), null_value=NULL_VALUE, curves=CURVES, dataset_type="core"
        ).getvalue()

        assert content.index("~Core_Parameter") < content.index("~Core_Definition") < content.index("~Core_Data")
        assert "~Core_Data | Core_Definition" in content
        [section] = read_las(content.encode())
        assert section["data"].columns == ["DEPTH", "PHIT"]
        assert section["data"]["PHIT"].to_list() == [0.1, None, 0.3, 0.4]
        assert section["curves"]["PHIT"]["unit"] == "v/v"

    def test_las3_log_output_has_required_structure_and_well_headers(self) -> None:
        content = write_las_to_stream(_data([100.0, 100.5, 101.0]), null_value=NULL_VALUE, curves=CURVES).getvalue()

        section_names = [line.split(maxsplit=1)[0] for line in content.splitlines() if line.startswith("~")]
        assert section_names == ["~Version", "~Well", "~Parameter", "~Curve", "~ASCII"]
        [section] = read_las(content.encode())
        version_headers = section["headers"]["version"]
        well = {name: item["value"] for name, item in section["headers"]["well"].items()}

        assert list(version_headers)[:3] == ["VERS", "WRAP", "DLM"]
        assert [version_headers[name]["value"] for name in ("VERS", "WRAP", "DLM")] == ["3.0", "NO", "SPACE"]
        assert list(well)[:4] == ["STRT", "STOP", "STEP", "NULL"]
        required = {"COMP", "WELL", "FLD", "LOC", "SRVC", "CTRY", "DATE", "LATI", "LONG", "GDAT"}
        assert required <= set(well)
        assert [Decimal(well[name]) for name in ("STRT", "STOP", "STEP", "NULL")] == [
            Decimal("100.0"),
            Decimal("101.0"),
            Decimal("0.5"),
            Decimal(str(NULL_VALUE)),
        ]

    def test_core_export_quotes_well_values_and_writes_decimal_nulls(self) -> None:
        well = {"COMP": {"value": "Equinor Energy"}, "WELL": {"value": "TEST 1/2-3"}}

        content = write_las_to_stream(
            _data([100.0, 101.0]), null_value=NULL_VALUE, curves=CURVES, well=well, dataset_type="core"
        ).getvalue()

        lines = content.splitlines()
        assert {"NULL. -9999.0 : NULL VALUE", 'COMP. "Equinor Energy" :', 'WELL. "TEST 1/2-3" :'} <= set(lines)
        assert content.split("~Core_Data", 1)[1].splitlines()[2].split() == ["101.0", "-9999.0"]
        [section] = read_las(content.encode())
        assert section["headers"]["well"]["COMP"]["value"] == "Equinor Energy"
        assert section["headers"]["well"]["WELL"]["value"] == "TEST 1/2-3"

    @pytest.mark.parametrize("value", ["A|B", "A{B}", "A}B"])
    def test_core_export_quotes_reserved_well_value_characters(self, value: str) -> None:
        content = write_las_to_stream(
            _data([100.0]), null_value=NULL_VALUE, well={"WELL": {"value": value}}, dataset_type="core"
        ).getvalue()
        [section] = read_las(content.encode())

        assert section["headers"]["well"]["WELL"]["value"] == value

    def test_las3_rejects_unit_quote_that_exposes_an_association_in_the_value(self) -> None:
        with pytest.raises(LasWriteError, match="LAS header WELL"):
            write_las_to_stream(_data([100.0]), null_value=NULL_VALUE, well={"WELL": {"unit": 'in"', "value": "A|B"}})

    def test_writes_missing_standard_well_headers(self) -> None:
        well = {"CTRY": {"value": "us"}, "STAT": {"value": "CO"}}

        content = write_las_to_stream(_data([100.0]), null_value=NULL_VALUE, well=well).getvalue()
        [section] = read_las(content.encode())
        headers = section["headers"]["well"]

        assert [headers[name]["value"] for name in ("STAT", "CNTY", "API", "LATI", "LONG")] == ["CO", "", "", "", ""]
        assert headers["COMP"]["description"] == "COMPANY"

    def test_core_export_supports_non_numeric_first_column(self) -> None:
        data = pl.DataFrame({"SAMPLE": ["Alpha", "Bravo"], "VALUE": [1.0, 2.0]})

        content = write_las_to_stream(data, null_value=NULL_VALUE, dataset_type="core").getvalue()
        [section] = read_las(content.encode())
        well = section["headers"]["well"]

        assert section["data"].rows() == [("Alpha", 1.0), ("Bravo", 2.0)]
        assert Decimal(well["STRT"]["value"]) == Decimal(well["STOP"]["value"]) == Decimal(str(NULL_VALUE))

    def test_writes_null_for_missing_text_but_keeps_literal_null_tokens(self) -> None:
        data = pl.DataFrame(
            {"DEPTH": [100.0, 101.0, 102.0, 103.0], "TEXT": pl.Series(["-9999", "NaN", None, -9999], dtype=pl.Object)}
        )

        content = write_las_to_stream(data, null_value=NULL_VALUE, dataset_type="core").getvalue()
        [section] = read_las(content.encode())

        assert content.splitlines()[-2:] == ["102.0 -9999.0", "103.0 -9999.0"]
        assert section["data"]["TEXT"].to_list() == ["-9999", "NaN", None, None]

    def test_writes_a_single_quote_character_in_space_delimited_text(self) -> None:
        data = _with_column(_data([100.0, 101.0]), "SIZE", ['3"', '2"'])

        content = write_las_to_stream(data, null_value=NULL_VALUE, dataset_type="core").getvalue()
        [section] = read_las(content.encode())

        assert section["data"]["SIZE"].to_list() == ['3"', '2"']

    def test_rejects_double_quotes_in_las3_well_values(self) -> None:
        with pytest.raises(LasWriteError, match="well header WELL contains unsupported double quotes"):
            write_las_to_stream(_data([100.0]), null_value=NULL_VALUE, well={"WELL": {"value": 'a "quoted" well'}})

    @pytest.mark.parametrize("line_break", ["\n", "\r", "\u2028"])
    def test_rejects_line_breaks_in_las3_well_values(self, line_break: str) -> None:
        with pytest.raises(LasWriteError, match="well header WELL cannot contain line breaks"):
            write_las_to_stream(_data([100.0]), null_value=NULL_VALUE, well={"WELL": {"value": f"a{line_break}b"}})

    def test_rejects_nonempty_other_section(self) -> None:
        with pytest.raises(LasWriteError, match="~Other"):
            write_las_to_stream(_data([100.0]), null_value=NULL_VALUE, other="Important metadata")

    def test_reports_unknown_header_fields_as_write_errors(self) -> None:
        with pytest.raises(LasWriteError, match="WELL.*descr"):
            write_las_to_stream(_data([100.0]), null_value=NULL_VALUE, well={"WELL": {"descr": "Well name"}})

    def test_writes_null_header_from_null_value(self) -> None:
        well = {"NULL": {"value": "-1", "description": "Ignored"}}

        content = write_las_to_stream(_data([100.0, 101.0]), null_value=-999.25, well=well).getvalue()
        [section] = read_las(content.encode())

        assert section["headers"]["well"]["NULL"]["value"] == "-999.25"
        assert section["data"]["PHIT"].to_list() == [0.1, None]
        with pytest.raises(LasWriteError, match="null value must be finite"):
            write_las_to_stream(_data([100.0]), null_value=float("nan"))

    @pytest.mark.parametrize(
        ("depths", "step"),
        [
            ([100.0], "0"),
            ([100.0, 100.1, 100.2, 100.3], "0.1"),
            ([100.0, 100.1, 100.2000000005], "0"),
            ([2328.0, 2328.35, 2328.65, 2329.0], "0"),
        ],
        ids=["single-row", "regular", "almost-regular", "irregular"],
    )
    def test_writes_index_headers(self, depths: list[float], step: str) -> None:
        content = write_las_to_stream(_data(depths), null_value=NULL_VALUE).getvalue()

        [section] = read_las(content.encode())
        well = section["headers"]["well"]
        assert Decimal(well["STRT"]["value"]) == Decimal(str(depths[0]))
        assert Decimal(well["STOP"]["value"]) == Decimal(str(depths[-1]))
        assert Decimal(well["STEP"]["value"]) == Decimal(step)

    def test_writes_las3_log_with_normalized_nulls(self) -> None:
        content = write_las_to_stream(
            _data([100.0, 100.5, 101.0, 101.5]), null_value=NULL_VALUE, curves=CURVES
        ).getvalue()

        assert [line.split() for line in content.split("~ASCII", 1)[1].splitlines()[1:]] == [
            ["100.0", "0.1"],
            ["100.5", str(NULL_VALUE)],
            ["101.0", "0.3"],
            ["101.5", "0.4"],
        ]
        [section] = read_las(content.encode())
        assert section["headers"]["version"]["VERS"]["value"] == "3.0"
        assert section["curves"]["PHIT"]["unit"] == "v/v"
        assert section["curves"]["PHIT"]["description"] == "Porosity"

    @pytest.mark.parametrize("version", ["2.0", "3.0"])
    def test_preserves_numeric_values_and_index_header_precision(self, version: Literal["2.0", "3.0"]) -> None:
        depths = [100.123456, 100.123457]
        porosity = [0.12345678901234567, 1e-10]
        data = pl.DataFrame({"DEPTH": depths, "PHIT": porosity})

        content = write_las_to_stream(data, null_value=NULL_VALUE, curves=CURVES, version=version).getvalue()
        if version == "2.0":
            data_section = content.split("~ASCII", 1)[1]
            assert "0.0000000001" in data_section
            assert "1e-10" not in data_section
        [section] = read_las(content.encode())

        assert section["data"].rows() == list(zip(depths, porosity, strict=True))
        well = section["headers"]["well"]
        assert Decimal(well["STRT"]["value"]) == Decimal(str(depths[0]))
        assert Decimal(well["STOP"]["value"]) == Decimal(str(depths[-1]))
        assert Decimal(well["STEP"]["value"]) == Decimal("0.000001")

    @pytest.mark.parametrize("declared_string_format", [False, True])
    def test_formats_mixed_values_and_quotes_raw_text(self, declared_string_format: bool) -> None:
        texts = ["fine sand", "coarse rock"]
        data = pl.DataFrame(
            {"DEPTH": [100.123456, 100.123457], "VALUE": [1.0, 1e-10], "MISSING": [None, None], "NAME": texts}
        )
        curves = {"NAME": {"description": "Name", "format": "S"}} if declared_string_format else {}

        content = write_las_to_stream(data, null_value=-9999, curves=curves, dataset_type="core").getvalue()
        [section] = read_las(content.encode())
        rows = content.split("~Core_Data", 1)[1].splitlines()[1:]

        assert [row.split()[:3] for row in rows] == [
            ["100.123456", "1.0", "-9999.0"],
            ["100.123457", "0.0000000001", "-9999.0"],
        ]
        assert section["data"]["NAME"].to_list() == texts
        assert section["data"]["VALUE"].to_list() == [1, 1e-10]
        assert section["curves"]["NAME"]["format"] == "S"

    def test_writes_dates_with_the_declared_or_default_format(self) -> None:
        data = pl.DataFrame(
            {
                "DEPTH": [100.0, 101.0],
                "SAMPLED": [date(2025, 3, 4), None],
                "LOGGED": [date(2025, 3, 4), date(2025, 12, 31)],
            }
        )
        curves = {"SAMPLED": {"description": "Sample date", "format": "MM/DD/YYYY"}}

        content = write_las_to_stream(data, null_value=NULL_VALUE, curves=curves).getvalue()
        [section] = read_las(content.encode())

        assert "SAMPLED.  : Sample date {MM/DD/YYYY}" in content
        assert content.splitlines()[-2:] == ['100.0 "03/04/2025" "04/03/2025"', '101.0 -9999.0 "31/12/2025"']
        assert section["curves"]["LOGGED"]["format"] == "DD/MM/YYYY"
        assert section["data"].select("SAMPLED", "LOGGED").equals(data.select("SAMPLED", "LOGGED"))

    @pytest.mark.parametrize("value", ["not a date", "02/29/2025", "25/12/2025", time(12, 30)])
    def test_rejects_dates_that_do_not_match_the_column_format(self, value: str | time) -> None:
        data = pl.DataFrame({"DEPTH": [100.0], "SAMPLED": [value]})

        with pytest.raises(LasWriteError, match="SAMPLED"):
            write_las_to_stream(data, null_value=NULL_VALUE, curves={"SAMPLED": {"format": "MM/DD/YYYY"}})

    def test_writes_valid_date_strings_and_missing_dates(self) -> None:
        data = pl.DataFrame({"DEPTH": [1, 2, 3], "SAMPLED": ["03/04/2025", "", None]})
        stream = write_las_to_stream(data, null_value=NULL_VALUE, curves={"SAMPLED": {"format": "MM/DD/YYYY"}})

        [section] = read_las(stream.read().encode())
        assert section["data"]["SAMPLED"].to_list() == [date(2025, 3, 4), None, None]

    def test_read_section_writes_back_unchanged(self) -> None:
        data = pl.DataFrame(
            {
                "DEPTH": [100.0, 100.5],
                "Number": ["0001", None],
                "Count": [7, None],
                "Por": [0.03, None],
                "Date": [date(2025, 3, 4), None],
            }
        )
        curves = {"DEPTH": {"unit": "m"}, "Date": {"format": "MM/DD/YYYY", "association": "RUN[1]"}}
        well = {"WELL": {"value": "A 1", "description": "Well name"}}
        content = write_las_to_stream(data, null_value=-999.25, curves=curves, well=well).getvalue()

        [section] = read_las(content.encode())
        again = write_las_to_stream(
            section["data"], null_value=-999.25, curves=section["curves"], well=section["headers"]["well"]
        ).getvalue()

        assert again == content
        assert section["data"].equals(data)

    @pytest.mark.parametrize("text", ['a "quoted" rock', '"a ""quoted"" rock"'])
    def test_rejects_strings_with_embedded_quotes(self, text: str) -> None:
        data = _with_column(_data([100.0]), "NAME", [text])

        with pytest.raises(LasWriteError, match="cannot be represented"):
            write_las_to_stream(data, null_value=NULL_VALUE, dataset_type="core")

    @pytest.mark.parametrize("section", ["curve", "parameter"])
    @pytest.mark.parametrize("format_spec", ["F8.2", "I5", "S12", "E0.00E+00"])
    def test_writer_does_not_claim_to_emit_fixed_width_formats(self, section: str, format_spec: str) -> None:
        data = _with_column(_data([100.0]), "SAMPLE", [1])
        item = {"SAMPLE": {"value": "1", "format": format_spec}}

        with pytest.raises(LasWriteError, match="Unsupported LAS writing format"):
            if section == "curve":
                write_las_to_stream(data, null_value=NULL_VALUE, curves=item)
            else:
                write_las_to_stream(data, null_value=NULL_VALUE, parameters=item)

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
        with pytest.raises(LasWriteError, match="LAS log index"):
            write_las_to_stream(_data(index), null_value=NULL_VALUE, dataset_type="log")

    def test_accepts_decreasing_las3_log_index(self) -> None:
        content = write_las_to_stream(_data([101.0, 100.5, 100.0]), null_value=NULL_VALUE).getvalue()
        [section] = read_las(content.encode())
        assert section["data"]["DEPTH"].to_list() == [101.0, 100.5, 100.0]
        assert Decimal(section["headers"]["well"]["STEP"]["value"]) == Decimal("-0.5")

    def test_rejects_empty_las3_log_index(self) -> None:
        with pytest.raises(LasWriteError, match="at least one row"):
            write_las_to_stream(_data([]), null_value=NULL_VALUE)

    def test_core_index_may_be_non_monotonic(self) -> None:
        content = write_las_to_stream(
            _data([100.0, 101.0, 100.5]), null_value=NULL_VALUE, dataset_type="core"
        ).getvalue()
        [section] = read_las(content.encode())
        assert section["data"]["DEPTH"].to_list() == [100.0, 101.0, 100.5]

    @pytest.mark.parametrize("delimiter", ["COMMA", "TAB"])
    @pytest.mark.parametrize("dataset_type", ["log", "core"])
    def test_declared_delimiter_matches_emitted_data(
        self, delimiter: Literal["COMMA", "TAB"], dataset_type: Literal["log", "core"]
    ) -> None:
        content = write_las_to_stream(
            _data([100.0, 101.0]), null_value=NULL_VALUE, delimiter=delimiter, dataset_type=dataset_type
        ).getvalue()
        [section] = read_las(content.encode())

        assert section["headers"]["version"]["DLM"]["value"] == delimiter
        assert content.splitlines()[-1] == {"COMMA": "101.0,-9999.0", "TAB": "101.0\t-9999.0"}[delimiter]
        assert section["data"].rows() == [(100.0, 0.1), (101.0, None)]

    def test_comma_delimiter_preserves_well_and_version_values_and_associations(self) -> None:
        curves = {"DEPTH": {"description": "Depth", "association": "RUN[1],RUN[2]"}}

        content = write_las_to_stream(
            _data([100.0]),
            null_value=NULL_VALUE,
            curves=curves,
            well={"COMP": {"value": "ACME,Inc"}},
            version_headers={"PROG": {"value": "ACME,Inc", "description": "Program"}},
            delimiter="COMMA",
            dataset_type="core",
        ).getvalue()
        [section] = read_las(content.encode())

        assert section["headers"]["well"]["COMP"]["value"] == "ACME,Inc"
        assert section["headers"]["version"]["PROG"]["value"] == "ACME,Inc"
        assert "Depth {F} | RUN[1],RUN[2]" in content

    @pytest.mark.parametrize("version", ["2.0", "3.0"])
    def test_preserves_extra_version_headers_but_writes_its_own_settings(self, version: Literal["2.0", "3.0"]) -> None:
        [source] = read_las(
            b"~Version\nvers. 3.0\nwrap. NO\ndlm. COMMA\nPROG. Logger : Program\n"
            b"~Well\n~Curve\nDEPTH.m : Depth {F}\n~ASCII\n100\n"
        )
        stream = write_las_to_stream(
            source["data"],
            null_value=NULL_VALUE,
            curves=source["curves"],
            version=version,
            version_headers=source["headers"]["version"],
        )

        [result] = read_las(stream.read().encode())
        headers = result["headers"]["version"]
        assert headers["PROG"] == source["headers"]["version"]["PROG"]
        assert {key: item["value"] for key, item in headers.items() if key != "PROG"} == {
            "VERS": version,
            "WRAP": "NO",
            **({"DLM": "SPACE"} if version == "3.0" else {}),
        }

    def test_keeps_the_delimiter_in_parameter_values_and_associations(self) -> None:
        parameters = {
            "RUN_DEPTH[1]": {
                "unit": "m",
                "value": "100.0,200.0",
                "description": "depth interval",
                "format": "F",
                "association": "RUN[1],RUN[2]",
            }
        }

        content = write_las_to_stream(
            _data([100.0, 101.0]), null_value=NULL_VALUE, parameters=parameters, delimiter="COMMA"
        ).getvalue()

        assert "RUN_DEPTH[1].m 100.0,200.0 : depth interval {F} | RUN[1],RUN[2]" in content

    @pytest.mark.parametrize(
        ("value", "message"),
        [("first\nsecond", "cannot contain line breaks"), ('ACME "Inc"', "contains unsupported double quotes")],
    )
    def test_rejects_unrepresentable_scalar_parameter_values(self, value: str, message: str) -> None:
        parameters = {"COMPANY": {"value": value, "description": "Company", "format": "S"}}

        with pytest.raises(LasWriteError, match=f"LAS parameter COMPANY {message}"):
            write_las_to_stream(_data([100.0]), null_value=NULL_VALUE, parameters=parameters)

    def test_preserves_explicit_exponential_and_integer_formats(self) -> None:
        data = _data([100.0]).with_columns(SMALL=pl.lit(1e-10), COUNT=pl.lit(42))
        curves = {"SMALL": {"format": "E"}, "COUNT": {"format": "I"}}

        content = write_las_to_stream(data, null_value=NULL_VALUE, curves=curves).getvalue()

        assert content.splitlines()[-1].split()[-2:] == ["1E-10", "42"]

    def test_rejects_integers_that_cannot_be_read_as_int64(self) -> None:
        data = pl.DataFrame({"DEPTH": [100.0], "COUNT": [2**63]})

        with pytest.raises(LasWriteError, match="Int64"):
            write_las_to_stream(data, null_value=NULL_VALUE, curves={"COUNT": {"format": "I"}})

    @pytest.mark.parametrize(
        ("mnemonic", "unit", "index", "message"),
        [
            ("MD", "m", [100.0, 100.5], "index curve must be DEPT, DEPTH, TIME, or INDEX, not 'MD'"),
            ("DEPT", "cm", [100.0, 100.5], "depth index unit must be M, F, or FT, not 'cm'"),
            ("DEPT", "m", [100.25, 100.75], "STRT and STOP must be whole multiples of STEP 0.50"),
        ],
    )
    def test_las2_export_rejects_nonconforming_index(
        self, mnemonic: str, unit: str, index: list[float], message: str
    ) -> None:
        with pytest.raises(LasWriteError, match=re.escape(message)):
            write_las_to_stream(
                pl.DataFrame({mnemonic: index}),
                null_value=NULL_VALUE,
                curves={mnemonic: {"unit": unit}},
                version="2.0",
            )

    @pytest.mark.parametrize(
        ("mnemonic", "unit", "index", "step"),
        [
            ("TIME", "s", [0.0, 0.3, 0.6], "0.3"),
            ("DEPT", "ft", [100.25, 100.5, 101.0], "0"),
            ("INDEX", "na", [3.0, 2.0, 1.0], "-1"),
        ],
        ids=["time-in-any-unit", "irregular-depth", "descending-index"],
    )
    def test_las2_export_accepts_conforming_index(
        self, mnemonic: str, unit: str, index: list[float], step: str
    ) -> None:
        content = write_las_to_stream(
            pl.DataFrame({mnemonic: index}), null_value=NULL_VALUE, curves={mnemonic: {"unit": unit}}, version="2.0"
        ).getvalue()
        [section] = read_las(content.encode())

        assert section["data"][mnemonic].to_list() == index
        assert Decimal(section["headers"]["well"]["STEP"]["value"]) == Decimal(step)

    @pytest.mark.parametrize(
        ("field", "text", "message"),
        [
            ("well", "Brønn", "LAS 2 allows only printable ASCII; line 9 contains 'ø'"),
            ("well", "A\tB", "LAS 2 allows only printable ASCII; line 9 contains '\\t'"),
            ("other", "A\u2028B", "LAS 2 allows only printable ASCII"),
            ("other", "~Extra notes", "LAS 2 ~Other lines cannot start with '~'"),
        ],
    )
    def test_las2_export_rejects_text_it_cannot_represent(self, field: str, text: str, message: str) -> None:
        with pytest.raises(LasWriteError, match=re.escape(message)):
            if field == "well":
                write_las_to_stream(
                    _data([100.0]), null_value=NULL_VALUE, curves=CURVES, well={"WELL": {"value": text}}, version="2.0"
                )
            else:
                write_las_to_stream(_data([100.0]), null_value=NULL_VALUE, curves=CURVES, other=text, version="2.0")

    @pytest.mark.parametrize("version", ["2.0", "3.0"])
    @pytest.mark.parametrize(
        ("mnemonic", "unit", "description", "message"),
        [
            ("GR", "API", "Gamma: corrected", "LAS header GR description cannot contain ':'"),
            ("GR", "G API", "Gamma", "LAS header GR unit cannot contain ' '"),
            ("G.R", "API", "Gamma", "LAS header G.R mnemonic cannot contain '.'"),
            ("#GR", "API", "Gamma", "LAS header mnemonic '#GR' must be nonempty and cannot start with '#'"),
        ],
    )
    def test_rejects_headers_that_would_be_read_back_differently(
        self, version: Literal["2.0", "3.0"], mnemonic: str, unit: str, description: str, message: str
    ) -> None:
        data = _with_column(_data([100.0]), mnemonic, [1.0])
        curves = CURVES | {mnemonic: {"unit": unit, "description": description}}

        with pytest.raises(LasWriteError, match=re.escape(message)):
            write_las_to_stream(data, null_value=NULL_VALUE, curves=curves, version=version)

    def test_las3_rejects_reserved_characters_in_unquoted_numeric_parameter(self) -> None:
        parameters = {"RANGE": {"value": "1|2", "description": "Range", "format": "F"}}

        with pytest.raises(LasWriteError, match=re.escape("LAS header RANGE value cannot contain '|'")):
            write_las_to_stream(_data([100.0]), null_value=NULL_VALUE, parameters=parameters)
