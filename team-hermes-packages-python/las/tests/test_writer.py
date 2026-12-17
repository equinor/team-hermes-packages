import re
from decimal import Decimal
from io import StringIO
from typing import Literal

import lasio
import pytest

from team_hermes.las import read_las, write_las_to_stream

NULL_VALUE = -9999.0


def _minimal_las(depths: list[float]) -> lasio.LASFile:
    las = lasio.LASFile()
    las.well["NULL"].value = NULL_VALUE
    las.append_curve("DEPTH", depths, unit="m", descr="Depth")
    las.append_curve("PHIT", [0.1, float("nan"), 0.3, 0.4][: len(depths)], unit="v/v", descr="Porosity")
    return las


class TestWriteLasToStream:
    def test_las2_stream_is_readable_by_lasio_and_preserves_other_section(self) -> None:
        las = _minimal_las([100.0, 101.0])
        las.well["NULL"].value = -123.25
        las.other = "Free-form metadata"

        with write_las_to_stream(las, null_value=-123.25, version="2.0") as stream:
            content = stream.read()
            parsed = lasio.read(StringIO(content), null_policy="none")

        sections = [
            line.lstrip().split(maxsplit=1)[0].upper()
            for line in content.splitlines()
            if line.lstrip().startswith("~")
        ]
        assert [section[1:2] for section in sections] == ["V", "W", "C", "P", "O", "A"]
        assert {"V", "W", "C", "A"} <= {section[1:2] for section in sections}
        assert sections[-1].startswith("~ASCII")
        assert parsed.version["VERS"].value == 2.0
        assert parsed.well["NULL"].value == -123.25
        assert parsed.keys() == ["DEPTH", "PHIT"]
        assert parsed.data.tolist() == [[100.0, 0.1], [101.0, -123.25]]
        assert parsed.other.strip() == "Free-form metadata"

    def test_las2_export_rejects_core_dataset(self) -> None:
        with pytest.raises(ValueError, match="LAS 2 cannot represent a LAS 3 Core data set"):
            write_las_to_stream(_minimal_las([100.0]), null_value=NULL_VALUE, version="2.0", dataset_type="core")

    @pytest.mark.parametrize("delimiter", ["COMMA", "TAB"])
    def test_las2_export_always_uses_spaces_without_mutating_input(self, delimiter: str) -> None:
        las = _minimal_las([100.0, 101.0])
        las.version["DLM"] = lasio.HeaderItem("DLM", value=delimiter)

        content = write_las_to_stream(las, null_value=NULL_VALUE, version="2.0").getvalue()
        data, metadata = read_las(content.encode(), "las2-delimiter.las")

        assert "DLM" not in metadata[0]["headers"]["version"]
        assert content.split("~ASCII", 1)[1].splitlines()[1] == "100.0 0.1"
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

    def test_las3_log_output_has_required_structure_and_well_headers(self) -> None:
        las = _minimal_las([100.0, 100.5, 101.0])

        content = write_las_to_stream(las, null_value=NULL_VALUE).getvalue()
        section_lines = [line for line in content.splitlines() if line.lstrip().startswith("~")]
        section_names = [line.lstrip().split(maxsplit=1)[0] for line in section_lines]
        assert section_names[:2] == ["~Version", "~Well"]
        assert section_names[-1] == "~ASCII"
        assert section_names[2:] == ["~Parameter", "~Curve", "~ASCII"]

        version_start = content.index("~Version")
        well_start = content.index("~Well")
        parameter_start = content.index("~Parameter")
        version_items = [
            lasio.reader.read_header_line(line)
            for line in content[version_start:well_start].splitlines()[1:]
            if line.strip() and not line.lstrip().startswith("#")
        ]
        well_items = [
            lasio.reader.read_header_line(line)
            for line in content[well_start:parameter_start].splitlines()[1:]
            if line.strip() and not line.lstrip().startswith("#")
        ]
        version_headers = {item["name"]: item["value"] for item in version_items}
        well_headers = {item["name"]: item["value"] for item in well_items}

        assert [item["name"] for item in version_items[:3]] == ["VERS", "WRAP", "DLM"]
        assert version_headers["VERS"] == "3.0"
        assert version_headers["WRAP"].upper() == "NO"
        assert version_headers["DLM"].upper() in {"SPACE", "COMMA", "TAB"}
        assert [item["name"] for item in well_items[:3]] == ["STRT", "STOP", "STEP"]
        assert {"STRT", "STOP", "STEP", "NULL", "COMP", "WELL", "FLD", "LOC", "SRVC", "CTRY", "DATE"} <= set(
            well_headers
        )
        assert {"LATI", "LONG", "GDAT"} <= set(well_headers) or {"X", "Y", "HZCS", "GDAT"} <= set(well_headers)
        assert Decimal(well_headers["STRT"]) == Decimal("100.0")
        assert Decimal(well_headers["STOP"]) == Decimal("101.0")
        assert Decimal(well_headers["STEP"]) == Decimal("0.5")
        assert Decimal(well_headers["NULL"]) == Decimal(str(NULL_VALUE))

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

    def test_las3_rejects_unit_quote_that_exposes_an_association_in_the_value(self) -> None:
        las = _minimal_las([100.0])
        las.well["WELL"].unit = 'in"'
        las.well["WELL"].value = "A|B"

        with pytest.raises(ValueError, match="LAS header WELL"):
            write_las_to_stream(las, null_value=NULL_VALUE)

    def test_core_export_adds_required_coordinate_headers(self) -> None:
        content = write_las_to_stream(_minimal_las([100.0]), null_value=NULL_VALUE, dataset_type="core").getvalue()

        _, metadata = read_las(content.encode(), "coordinates.las")
        well = metadata[0]["headers"]["well"]
        assert {name: well[name]["value"] for name in ("LATI", "LONG", "GDAT")} == {"LATI": "", "LONG": "", "GDAT": ""}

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

    def test_us_well_headers_are_completed_without_mutating_input(self) -> None:
        las = _minimal_las([100.0])
        las.well["CTRY"].value = "us"
        las.well["STAT"].value = "CO"
        del las.well["CNTY"]
        del las.well["API"]

        content = write_las_to_stream(las, null_value=NULL_VALUE).getvalue()
        _, metadata = read_las(content.encode(), "us.las")
        well = metadata[0]["headers"]["well"]
        assert [well[name]["value"] for name in ("STAT", "CNTY", "API")] == ["CO", "", ""]
        assert "CNTY" not in las.well and "API" not in las.well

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
        content = write_las_to_stream(_minimal_las(depths), null_value=NULL_VALUE).getvalue()

        _, metadata = read_las(content.encode(), "index-headers.las")
        well = metadata[0]["headers"]["well"]
        assert Decimal(well["STRT"]["value"]) == Decimal(str(depths[0]))
        assert Decimal(well["STOP"]["value"]) == Decimal(str(depths[-1]))
        assert Decimal(well["STEP"]["value"]) == Decimal(step)

    def test_writes_las3_log_with_normalized_nulls(self) -> None:
        content = write_las_to_stream(_minimal_las([100.0, 100.5, 101.0, 101.5]), null_value=NULL_VALUE).getvalue()

        sections = [line.split()[0] for line in content.splitlines() if line.startswith("~")]
        assert sections == ["~Version", "~Well", "~Parameter", "~Curve", "~ASCII"]
        assert [line.split() for line in content.split("~ASCII", 1)[1].splitlines()[1:]] == [
            ["100.0", "0.1"],
            ["100.5", str(NULL_VALUE)],
            ["101.0", "0.3"],
            ["101.5", "0.4"],
        ]
        _, metadata = read_las(content.encode(), "log.las")
        assert metadata[0]["headers"]["version"]["VERS"]["value"] == "3.0"
        assert metadata[0]["curves"]["PHIT"]["unit"] == "v/v"
        assert metadata[0]["curves"]["PHIT"]["description"] == "Porosity"

    @pytest.mark.parametrize("version", ["2.0", "3.0"])
    def test_preserves_numeric_values_and_index_header_precision(self, version: Literal["2.0", "3.0"]) -> None:
        depths = [100.123456, 100.123457]
        porosity = [0.12345678901234567, 1e-10]
        las = lasio.LASFile()
        las.well["NULL"].value = NULL_VALUE
        las.append_curve("DEPTH", depths, unit="m", descr="Depth {F}")
        las.append_curve("PHIT", porosity, unit="v/v", descr="Porosity {F}")

        content = write_las_to_stream(las, null_value=NULL_VALUE, version=version).getvalue()
        if version == "2.0":
            data_section = content.split("~ASCII", 1)[1]
            assert "0.0000000001" in data_section
            assert "1e-10" not in data_section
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

        with pytest.raises(ValueError, match="cannot be represented"):
            write_las_to_stream(las, null_value=NULL_VALUE, dataset_type="core")

    @pytest.mark.parametrize("section", ["curve", "parameter"])
    @pytest.mark.parametrize("format_spec", ["F8.2", "I5", "S12", "E0.00E+00"])
    def test_writer_does_not_claim_to_emit_fixed_width_formats(self, section: str, format_spec: str) -> None:
        las = _minimal_las([100.0])
        if section == "curve":
            las.append_curve("SAMPLE", [1], descr=f"Sample {{{format_spec}}}")
        else:
            las.params.append(lasio.HeaderItem("SAMPLE", value=1, descr=f"Sample {{{format_spec}}}"))

        with pytest.raises(ValueError, match="Unsupported LAS writing format"):
            write_las_to_stream(las, null_value=NULL_VALUE)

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
        with pytest.raises(ValueError, match="LAS log index"):
            write_las_to_stream(_minimal_las(index), null_value=NULL_VALUE, dataset_type="log")

    def test_accepts_decreasing_las3_log_index(self) -> None:
        content = write_las_to_stream(_minimal_las([101.0, 100.5, 100.0]), null_value=NULL_VALUE).getvalue()
        data, metadata = read_las(content.encode(), "descending.las")
        assert data[0]["DEPTH"].to_list() == [101.0, 100.5, 100.0]
        assert Decimal(metadata[0]["headers"]["well"]["STEP"]["value"]) == Decimal("-0.5")

    def test_rejects_empty_las3_log_index(self) -> None:
        with pytest.raises(ValueError, match="at least one row"):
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

        assert metadata[0]["headers"]["version"]["DLM"]["value"] == delimiter
        assert content.splitlines()[-1] == {"COMMA": "101.0,-9999.0", "TAB": "101.0\t-9999.0"}[delimiter]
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
        assert "Depth {F} | RUN[1],RUN[2]" in content

    def test_keeps_the_delimiter_in_parameter_values_and_associations(self) -> None:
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

        assert "RUN_DEPTH[1].m 100.0,200.0 : depth interval {F} | RUN[1],RUN[2]" in content

    @pytest.mark.parametrize(
        ("value", "message"),
        [("first\nsecond", "cannot contain line breaks"), ('ACME "Inc"', "contains unsupported double quotes")],
    )
    def test_rejects_unrepresentable_scalar_parameter_values(self, value: str, message: str) -> None:
        las = _minimal_las([100.0])
        las.params.append(lasio.HeaderItem("COMPANY", value=value, descr="Company {S}"))

        with pytest.raises(ValueError, match=f"LAS parameter COMPANY {message}"):
            write_las_to_stream(las, null_value=NULL_VALUE)

    def test_preserves_explicit_exponential_and_integer_formats(self) -> None:
        las = _minimal_las([100.0])
        las.append_curve("SMALL", [1e-10], descr="Small {E}")
        las.append_curve("COUNT", [42], descr="Count {I}")

        content = write_las_to_stream(las, null_value=NULL_VALUE).getvalue()

        assert content.splitlines()[-1].split()[-2:] == ["1E-10", "42"]

    def test_las2_export_rejects_mismatched_curve_lengths(self) -> None:
        las = _minimal_las([100.0, 101.0])
        las.append_curve("GR", [1.0], descr="Gamma")

        with pytest.raises(ValueError, match=r"matching data lengths: GR"):
            write_las_to_stream(las, null_value=NULL_VALUE, version="2.0")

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
        las = lasio.LASFile()
        las.well["NULL"].value = NULL_VALUE
        las.append_curve(mnemonic, index, unit=unit)

        with pytest.raises(ValueError, match=re.escape(message)):
            write_las_to_stream(las, null_value=NULL_VALUE, version="2.0")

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
        las = lasio.LASFile()
        las.well["NULL"].value = NULL_VALUE
        las.append_curve(mnemonic, index, unit=unit)

        content = write_las_to_stream(las, null_value=NULL_VALUE, version="2.0").getvalue()
        data, metadata = read_las(content.encode(), "index.las")

        assert data[0][mnemonic].to_list() == index
        assert Decimal(metadata[0]["headers"]["well"]["STEP"]["value"]) == Decimal(step)

    @pytest.mark.parametrize(
        ("field", "text", "message"),
        [
            ("well", "Brønn", "LAS 2 allows only printable ASCII; line 10 contains 'ø'"),
            ("well", "A\tB", "LAS 2 allows only printable ASCII; line 10 contains '\\t'"),
            ("other", "A\u2028B", "LAS 2 allows only printable ASCII"),
            ("other", "~Extra notes", "LAS 2 ~Other lines cannot start with '~'"),
        ],
    )
    def test_las2_export_rejects_text_it_cannot_represent(self, field: str, text: str, message: str) -> None:
        las = _minimal_las([100.0])
        if field == "well":
            las.well["WELL"].value = text
        else:
            las.other = text

        with pytest.raises(ValueError, match=re.escape(message)):
            write_las_to_stream(las, null_value=NULL_VALUE, version="2.0")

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
        las = _minimal_las([100.0])
        las.append_curve(mnemonic, [1.0], unit=unit, descr=description)

        with pytest.raises(ValueError, match=re.escape(message)):
            write_las_to_stream(las, null_value=NULL_VALUE, version=version)

    def test_las3_rejects_reserved_characters_in_unquoted_numeric_parameter(self) -> None:
        las = _minimal_las([100.0])
        las.params.append(lasio.HeaderItem("RANGE", value="1|2", descr="Range {F}"))

        with pytest.raises(ValueError, match=re.escape("LAS header RANGE value cannot contain '|'")):
            write_las_to_stream(las, null_value=NULL_VALUE)
