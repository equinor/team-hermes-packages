# Team Hermes LAS

Read LAS 2.0 and 3.0 well-log files into [Polars](https://pola.rs/) DataFrames,
or write a single data set from a [lasio](https://github.com/kinverarity1/lasio)
`LASFile`. The package covers the layouts used by Team Hermes, not the full
[LAS 3 specification](https://www.bc-er.ca/files/operations-documentation/Energy-Resource-Activity-Operations-Manual/Supporting-Documents/las3filestructure.pdf).

## Installation

From the repository root, build and install the wheel into an activated Python
3.12+ environment:

```shell
mise run python:build
uv pip install team-hermes-packages-python/dist/team_hermes_las-*.whl
```

See the [Python workspace guide](../README.md) for development prerequisites.

## Reading

Pass the file contents as bytes to `read_las(raw, file_path)`. The path is
recorded in the metadata; the reader does not open it. The function returns
`(frames, metadata)`: one DataFrame per data section, paired by position with
its curve definitions and headers. The reader reports parse errors as
`LasParseError`, a subclass of `ValueError`.

Numeric columns keep the file's missing-value marker (for example, `-9999`).
Use the matching section's well `NULL` header to replace it if you need Polars nulls.
LAS 2 numeric columns are returned as `Float64`; LAS 3 numeric columns may also
become `Float64` when their values cannot all be parsed as integers. In a
`Float64` column, integers with an absolute value greater than 2^53
(9,007,199,254,740,992) may be rounded and lose precision. For exact
preservation of large identifiers in LAS 3, declare the column as text (`{S}`).

- **LAS 2:** Data is whitespace-separated numbers, not CSV. `DLM` is ignored;
  for `WRAP=YES`, the curve count determines where each sample ends. Blank and
  comment lines are skipped. The reader does not reject samples based on their
  index mnemonic, units, or a stale `STRT`/`STOP`/`STEP` header. Unreadable
  numbers and incomplete rows still raise `LasParseError`.
- **LAS 3:** Only `WRAP=NO` is supported. `DLM` may be `SPACE` (the default),
  `COMMA`, or `TAB`. Quotes protect delimiters in a value. Empty comma- or
  tab-delimited fields stand for `NULL` (default `-9999` if the header is
  absent). In text columns an unquoted marker becomes a Polars null, while a
  quoted marker stays text. Data sections can share a column definition.

## Writing

`write_las_to_stream` takes a populated `lasio.LASFile` and returns a text
stream (`io.StringIO`). Supply nonempty curves of equal length and a finite
`null_value` matching the well `NULL` header. The writer uses this marker for
`None`, empty strings and numeric NaNs.

Each call writes one unwrapped data set: LAS 3.0 Log by default, LAS 3.0 Core
with `dataset_type="core"`, or LAS 2.0 Log with `version="2.0"`. LAS 2 emits
space-separated decimal numbers, never exponent notation. LAS 3 uses the
`LASFile`'s `DLM` (normally `SPACE`). Use that same delimiter in parameter
lists and associations; the writer does not convert them.

The writer raises `ValueError` for violations of these output rules:

- Header mnemonics must be nonempty, cannot start with `#` or `~`, and cannot
  contain whitespace, `.` or `:`. Units cannot contain whitespace or `:`, and
  description text cannot contain `:`. Colons in LAS 3 time formats such as
  `{hh:mm}` are allowed. Header fields cannot contain line breaks.
- In LAS 3, mnemonics, units, the description text before any `{format}` or
  `| association`, and unquoted values also cannot contain `{`, `}` or `|`. Well
  values and text parameters are quoted when needed; version values, curve
  values and numeric parameters must already use the intended delimiters.
  The writer rejects ambiguous quotes, for example a unit of `in"` followed
  by a quoted value of `"A|B"`: the `|` would be read as an association.
- LAS 2 output must be printable ASCII. The index curve must be `DEPT`, `DEPTH`,
  `TIME` or `INDEX`, and a depth index must be in `M`, `F` or `FT`. When `STEP`
  is nonzero, `STRT` and `STOP` must be whole multiples of it. The first
  non-space character of a `~Other` line cannot be `~`.

### Example: write and read back a log

```pycon
>>> import lasio
>>> from team_hermes.las import read_las, write_las_to_stream
>>> las = lasio.LASFile()
>>> las.well["NULL"].value = -9999
>>> las.append_curve("DEPTH", [100.0, 100.5], unit="m")
>>> las.append_curve("PHIT", [0.1, -9999], unit="v/v")
>>> text = write_las_to_stream(las, null_value=-9999).getvalue()
>>> frames, metadata = read_las(text.encode("utf-8"), "example.las")
>>> frames[0].rows()
[(100.0, 0.1), (100.5, -9999.0)]
>>> metadata[0]["curves"]["PHIT"]["unit"]
'v/v'

```

## Limitations

- Neither reading nor writing certifies LAS conformance. In particular, check
  the log index before using it for joins: the LAS 3 reader accepts missing
  and non-monotonic index values. An empty comma- or tab-delimited numeric
  index field becomes the `NULL` marker, not a Polars null.
- Reading returns tables and metadata, not a document you can write back
  unchanged. LAS 3 results follow file order but do not explicitly identify
  the data section or its associated definition by name. Each result includes
  only headers seen so far. Parameter sections after the last data section
  are not returned.
- LAS 3 array elements remain separate columns. Date and time values remain
  text. The reader does not enforce field widths, date formats, or integer-only
  values for `{I}`. Parameter lists and mnemonic associations remain strings.
- When writing a log, the first curve must be numeric, finite, non-`NULL`
  and strictly increasing or decreasing. The writer derives `STRT`, `STOP`
  and `STEP` from the first curve, using `STEP=0` for irregular spacing or a
  single row. For Core, a nonnumeric or missing first-column value makes
  `STRT` and `STOP` equal to `NULL` and `STEP` zero.
- The LAS 3 writer infers `{F}` or `{S}` for unformatted curves. It also
  supports unsized integer and exponential formats, date/time text, and array
  elements using these formats. It rejects fixed-width output declarations
  such as `{F8.2}` on curves and header lines rather than rounding or claiming
  to honor them. This is a writing limitation; the reader still accepts
  fixed-width declarations.
- LAS 3 cannot carry nonempty LAS 2 `~Other` content. The writer rejects
  multiline data strings and cannot escape embedded double quotes in text
  that also contains the selected delimiter.

## Development

Run the LAS tests, including the example above, from the repository root:

```shell
mise run python:test:las
```
