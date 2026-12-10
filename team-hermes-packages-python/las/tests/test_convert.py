from team_hermes.las.writer import convert_las2_to_las3

NULL_VALUE = -9999.0

_LAS2_CONTENT = """~Version ---------------------------------------------------
VERS.   2.0 : CWLS log ASCII Standard -VERSION 2.0
WRAP.    NO : One line per depth step
DLM . SPACE : Column Data Section Delimiter
~Well ------------------------------------------------------
STRT.m 100.00000 : START DEPTH
~Curve Information -----------------------------------------
DEPTH.m    : Depth
~Params ----------------------------------------------------
~Other -----------------------------------------------------
~ASCII -----------------------------------------------------
  100.00000
"""


class TestConvertLas2ToLas3:
    def test_bumps_vers_to_3_0(self) -> None:
        result = convert_las2_to_las3(_LAS2_CONTENT, null_value=NULL_VALUE)

        assert "VERS.   3.0 : CWLS log ASCII Standard -VERSION 3.0" in result

    def test_renames_params_section_to_parameter(self) -> None:
        result = convert_las2_to_las3(_LAS2_CONTENT, null_value=NULL_VALUE)

        assert "~Parameter ---" in result
        assert "~Params" not in result

    def test_removes_other_section_entirely(self) -> None:
        result = convert_las2_to_las3(_LAS2_CONTENT, null_value=NULL_VALUE)

        assert "~Other" not in result

    def test_injects_dlm_when_missing(self) -> None:
        content_without_dlm = _LAS2_CONTENT.replace("DLM . SPACE : Column Data Section Delimiter\n", "")

        result = convert_las2_to_las3(content_without_dlm, null_value=NULL_VALUE)

        assert "DLM . SPACE : Column Data Section Delimiter" in result
        assert result.index("DLM") < result.index("~Well")

    def test_normalizes_float_and_nan_nulls_in_data_section(self) -> None:
        content = _LAS2_CONTENT.replace("  100.00000\n", "     100.0    -9999.0      0.063        nan      -9999\n")

        data_line = convert_las2_to_las3(content, null_value=NULL_VALUE).splitlines()[-1]

        assert data_line.split() == ["100.0", "-9999.0", "0.063", "-9999.0", "-9999.0"]

    def test_keeps_column_alignment_when_normalizing_nulls(self) -> None:
        content = _LAS2_CONTENT.replace("  100.00000\n", "     100.0    -9999.0\n")

        data_line = convert_las2_to_las3(content, null_value=NULL_VALUE).splitlines()[-1]

        assert data_line == "     100.0    -9999.0"

    def test_leaves_quoted_text_containing_null_like_tokens_untouched(self) -> None:
        content = _LAS2_CONTENT.replace("  100.00000\n", '     100.0 "value -9999.0 nan"\n')

        data_line = convert_las2_to_las3(content, null_value=NULL_VALUE).splitlines()[-1]

        assert data_line == '     100.0 "value -9999.0 nan"'

    def test_does_not_touch_null_like_values_outside_data_section(self) -> None:
        content = _LAS2_CONTENT.replace("STRT.m 100.00000", "STRT.m -9999.0")

        result = convert_las2_to_las3(content, null_value=NULL_VALUE)

        assert "STRT.m -9999.0" in result

    def test_uses_the_supplied_null_value(self) -> None:
        content = _LAS2_CONTENT.replace("  100.00000\n", "100.0 -999.250 nan -9999.0\n")

        data_line = convert_las2_to_las3(content, null_value=-999.25).splitlines()[-1]

        assert data_line.split() == ["100.0", "-999.25", "-999.25", "-9999.0"]
