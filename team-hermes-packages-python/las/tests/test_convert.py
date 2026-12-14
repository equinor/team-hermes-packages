from decimal import Decimal

import pytest

from team_hermes.las import read_las
from team_hermes.las.writer import convert_las2_to_las3

NULL_VALUE = -9999.0

_LAS2_CONTENT = """~Version ---------------------------------------------------
VERS.   2.0 : CWLS log ASCII Standard -VERSION 2.0
WRAP.    NO : One line per depth step
DLM . SPACE : Column Data Section Delimiter
~Well ------------------------------------------------------
STRT.m 100.00000 : START DEPTH
WELL. TEST : WELL
NULL. -9999 : NULL VALUE
~Curve Information -----------------------------------------
DEPTH.m    : Depth
GR.API    : Gamma ray
RES.OHMM  : Resistivity
SP.MV     : Spontaneous potential
~Params ----------------------------------------------------
RUN. 1 : Run number
~Other -----------------------------------------------------
~ASCII -----------------------------------------------------
  100.00000  50  10  1
"""
_DATA_LINE = "  100.00000  50  10  1\n"


@pytest.mark.parametrize("include_delimiter", [True, False], ids=["with-dlm", "without-dlm"])
def test_converts_las2_data_and_headers_to_las3(include_delimiter: bool) -> None:
    content = _LAS2_CONTENT
    if not include_delimiter:
        content = content.replace("DLM . SPACE : Column Data Section Delimiter\n", "")

    result = convert_las2_to_las3(content, null_value=NULL_VALUE)
    data, metadata = read_las(result.encode(), "converted.las")

    assert data[0].to_dict(as_series=False) == {"DEPTH": [100.0], "GR": [50], "RES": [10], "SP": [1]}
    headers = metadata[0]["headers"]
    assert headers["version"]["VERS"]["value"] == "3.0"
    assert headers["version"]["DLM"]["value"] == "SPACE"
    assert headers.get("Parameter") == {
        "RUN": {"mnemonic": "RUN", "unit": "", "value": "1", "description": "Run number"},
    }
    assert "~Other" not in result


@pytest.mark.parametrize(
    ("row", "null_value", "expected"),
    [
        ("  100.0   -9999.00  -9.999E3    nan", -9999, "  100.0      -9999     -9999    -9999"),
        ('  100.0  "value -9999.0 nan"  nan  0.063', -9999.0, '  100.0  "value -9999.0 nan"  -9999.0  0.063'),
        ("100.0 -999.250 nan -9999.0", -999.25, "100.0  -999.25 -999.25 -9999.0"),
        (
            "9007199254740991 9007199254740992 9007199254740993 nan",
            9007199254740992,
            "9007199254740991 9007199254740992 9007199254740993 9007199254740992",
        ),
    ],
    ids=["exact-decimal-equivalence", "quoted-text", "custom-sentinel", "adjacent-large-integers"],
)
def test_normalizes_only_unquoted_matching_nulls_in_data(row: str, null_value: int | float, expected: str) -> None:
    header_value = f"{Decimal(str(null_value)):.3f}"
    content = _LAS2_CONTENT.replace(_DATA_LINE, f"{row}\n").replace("STRT.m 100.00000", f"STRT.m {header_value}")

    result = convert_las2_to_las3(content, null_value=null_value)

    assert result.splitlines()[-1] == expected
    assert f"STRT.m {header_value} : START DEPTH" in result
