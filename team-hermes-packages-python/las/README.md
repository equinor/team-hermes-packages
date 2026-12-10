# Team Hermes LAS

A limited internal helper for reading and writing LAS 2.0 and 3.0 well log files.
It is **not** a general or complete LAS 3 library: it covers the conventional
sections and data sets that Team Hermes
applications exchange. See [Limitations](#limitations) before relying on it.

Runtime dependencies are [lasio](https://github.com/kinverarity1/lasio) and
[Polars](https://pola.rs/). No other Team Hermes package is required.

## Installation

Build from this repository and install the wheel into an activated environment:

```shell
mise run python:build
uv pip install team-hermes-packages-python/dist/team_hermes_las-*.whl
```

See the [Python workspace guide](../README.md) for development prerequisites.

## Usage

Import the public API from `team_hermes.las`:

- `read_las(raw, file_path)` accepts bytes and returns parallel lists of Polars
  data frames and their section metadata.
- `write_las_to_stream(las, null_value=..., version="2.0" | "3.0",
dataset_type="log" | "core")` serializes a populated `lasio.LASFile`.
- `LasParseError` (a `ValueError`) is raised for the validation failures handled
  by the reader.

Metadata types such as `LasHeaderSection` and `LasSectionMeta` are available from
`team_hermes.las.types`; `find_header_item` (case-insensitive header lookup) is
available from `team_hermes.las.reader`.

## Example

```pycon
>>> import lasio
>>> from team_hermes.las import read_las, write_las_to_stream
>>> las = lasio.LASFile()
>>> las.well["NULL"].value = -9999
>>> las.append_curve("DEPTH", [100.0, 100.5], unit="m", descr="Depth {F}")
>>> las.append_curve("PHIT", [0.1, -9999], unit="v/v", descr="Porosity {F}")
>>> content = write_las_to_stream(las, null_value=-9999, dataset_type="core").getvalue()
>>> "~Core_Data | Core_Definition" in content
True
>>> data, metadata = read_las(content.encode(), "example.las")
>>> data[0].rows()
[(100.0, 0.1), (100.5, -9999.0)]
>>> metadata[0]["curves"]["PHIT"]["unit"]
'v/v'

```

## Configure

### Reading

LAS 2 input is read using lasio, including wrapped data and first-letter section
aliases (such as `~Curves` and `~Asc`); LAS 2 `~Other` text is available as
`headers["other"]`. LAS 3 data sections can refer to shared, indexed definitions.
The reader preserves numeric null sentinels; callers normalize numeric curves and
apply each section's declared well `NULL` value. LAS 3 `{S}` columns, including
array elements such as `{AS;0ms}`, preserve strings and leading zeroes; columns
inferred as text are also read as strings. Unquoted null sentinels in string
columns become missing values, while quoted sentinel-looking strings remain text.
Header and column mnemonics are matched case-insensitively. Measurement units are
taken from the file's curve definitions.

### Writing

`write_las_to_stream` accepts the null sentinel already configured in the well
header. LAS 2 output uses lasio's writer with round-trip float precision. LAS 3
uses lasio for headers and serializes the original curve arrays without its
five-decimal rounding or mixed-column type coercion. Index headers retain their
precision; irregular indices declare `STEP` zero. LAS 3 Log indexes must be
non-null and strictly increasing or decreasing. Numeric `{F}` tokens use decimal
notation. Strings are quoted and values containing double quotes are rejected.
Missing formats default to `{S}` for text columns or `{F}` for numeric columns.
Explicit numeric formats and string widths are honored; values that would be
rounded, truncated, or exceed a declared width are rejected. Parameter sections
precede definitions, and `DLM` is set to `SPACE` to match the emitted data.
Scalar parameter strings containing spaces are quoted; numeric multi-value
parameters retain their delimiters. Canadian well headers include `PROV`, `UWI`,
and `LIC`, adding empty values when absent.

Flattened array columns support the `A` format prefix and retain their
semicolon-separated spacing metadata. An array format without an explicit
element format defaults to `{F}`.

The serializer produces a single Log or Core data set. Nonempty `~Other` content
is rejected for LAS 3 rather than discarded. This is not a general, lossless
LAS 2 to LAS 3 converter.

## Limitations

The parser matches conventional data/definition sections and returns the current
normalized table and header representation. It does not preserve all LAS 3 syntax
or validate the complete specification. Header items expose optional `format` and
`association` fields separately from their descriptions, including date-time
formats containing colons. Array grouping and index validation, full format
validation, association resolution, and arbitrary document structures are not
implemented. The serializer is limited to one lasio-compatible data set and
inherits lasio's index assumptions. A more complete LAS document API remains
future work. Numeric integer values at or beyond the float64 exact-integer limit
(`2**53`) are rejected rather than silently rounded.

## Development

The README example is executed with `doctest` as part of the pytest suite.
Run the checks from the repository root:

```shell
mise run python:test:las
mise run python:lint
mise run python:typecheck
mise run python:build
```
