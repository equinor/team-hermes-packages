# Team Hermes LAS

Read LAS 2.0 and 3.0 well-log files into [Polars](https://pola.rs/) DataFrames,
and write one data set from a [lasio](https://github.com/kinverarity1/lasio)
`LASFile`. The package handles the layouts Team Hermes uses, not all of the CWLS
LAS 2.0 (February 2017 update) and
[LAS 3.0](https://www.bc-er.ca/files/operations-documentation/Energy-Resource-Activity-Operations-Manual/Supporting-Documents/las3filestructure.pdf)
specifications. Neither reading nor writing certifies that a file conforms to LAS.

## Installation

From the repository root, build and install the wheel into an activated Python
3.12+ environment:

```shell
mise run python:build
uv pip install team-hermes-packages-python/dist/team_hermes_las-*.whl
```

See the [Python workspace guide](../README.md) for development prerequisites.

## Quick start

Write a log, read it back, and replace the `NULL` marker with Polars nulls:

```pycon
>>> import lasio
>>> import polars as pl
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
>>> null = float(metadata[0]["headers"]["well"]["NULL"]["value"])
>>> frames[0].with_columns(pl.all().replace(null, None)).rows()
[(100.0, 0.1), (100.5, None)]

```

## Reading

`read_las(raw, file_path)` takes the file contents as bytes and returns
`(frames, metadata)`: one DataFrame per data section, with its metadata at the
same position. `file_path` is only recorded, not opened. Errors raise
`LasParseError`, a subclass of `ValueError`.

Each metadata entry has `curves` (column definitions keyed by mnemonic) and
`headers`: `version`, `well`, `file` (the path you passed), and other header
sections keyed by the first word of their title, such as `Parameter`. Each item
is a dict of strings: `mnemonic`, `unit`, `value`, `description`, and in LAS 3
`format` and `association` when present. A repeated mnemonic gets a key such as
`BS:1`; columns are named by these keys. LAS 2 `~Other` (under `other`) and
custom sections are plain text.

- LAS 2 columns are `Float64`. In LAS 3, a numeric column is `Int64` when every
  value is written as an integer that fits in 64 bits, even under `{F}`;
  otherwise it is `Float64`, which is exact only up to 2^53. Use `{S}` for large
  identifiers.
- Numeric columns keep the `NULL` marker. In LAS 3 text columns (`{S}`,
  date/time, or non-numeric data without a format), empty fields and unquoted
  markers become nulls.
- LAS 3 array elements stay separate columns, such as `NMR[1]`.

**LAS 2** (also used for `VERS` 1.2): data is whitespace-separated numbers, and
`DLM` is ignored. With `WRAP=YES`, samples are split by curve count, not by line.

**LAS 3**: `WRAP` must be `NO`, and `DLM` is `SPACE` (the default), `COMMA` or
`TAB`. Quotes protect delimiters, and empty `COMMA`/`TAB` fields mean `NULL`.
A data section uses the definition named after `|` in its title (`~Curve` for a
bare `~ASCII`), so data sections can share one. Each metadata entry holds only
the headers before its data section and does not name that section.

The reader parses rather than validates. It requires `~Version` first; LAS 2
also needs `~Well`, `~Curve` and one `~ASCII` section, and each LAS 3 data
section needs `~Well` and its definition before it. It does not check other
section order, required header lines, header-line associations, array numbering,
field widths, date formats, or the index (mnemonic, unit, missing values, order,
`STRT`/`STOP`/`STEP`), so check the index before joining on it. It accepts
UTF-8, Windows-1252 and Latin-1, and skips blank and comment lines anywhere in
data, where the specs are stricter.

## Writing

`write_las_to_stream(las, *, null_value, dataset_type="log", version="3.0")`
writes one unwrapped data set from a `LASFile` to an `io.StringIO`, without
modifying the input.

| Arguments             | Output                                                            |
| --------------------- | ----------------------------------------------------------------- |
| defaults              | LAS 3.0 Log: `~Parameter`, `~Curve`, `~ASCII`                     |
| `dataset_type="core"` | LAS 3.0 Core: `~Core_Parameter`, `~Core_Definition`, `~Core_Data` |
| `version="2.0"`       | LAS 2.0 Log                                                       |

- `null_value` must be finite and equal the well `NULL`. It is written for
  `None`, empty strings and NaN.
- Curves must be nonempty and equally long. A log's first curve is its index
  and must be numeric, finite, not `NULL`, and strictly increasing or decreasing.
- `STRT`, `STOP` and `STEP` come from the first curve, with `STEP=0` for
  irregular spacing. A Core table whose first column has text or `NULL` values
  gets `NULL` for `STRT` and `STOP`.
- LAS 2 uses CRLF line endings and LAS 3 uses LF; save with `newline=""` to keep
  them. LAS 2 numbers use plain decimal notation, as the spec allows no exponents.
- LAS 3 uses the `LASFile`'s `DLM` (lasio defaults to `SPACE`). Unformatted
  curves get `{F}`, or `{S}` if they contain text. Text data is quoted, and
  header text when needed. Other header values, such as numeric lists, are
  written as given, so separate list items with the `DLM` character.
- LAS 3 adds empty `LATI`, `LONG` and `GDAT` lines when missing (unless `X`,
  `Y`, `GDAT` and `HZCS` are set), and the lines required when `CTRY` is `ca` or
  `us`.

The writer raises `ValueError` for invalid or ambiguous output, for example for:

- header fields that would break the line layout: whitespace, `.` or `:` in a
  mnemonic; whitespace or `:` in a unit; `:` in a description; or line breaks.
  LAS 3 also rejects `{`, `}` and `|` in these fields.
- LAS 2 rule violations: non-printable-ASCII output, an index not named `DEPT`,
  `DEPTH`, `TIME` or `INDEX`, a depth unit other than `M`, `F` or `FT`, or
  `STRT`/`STOP` that are not whole multiples of a nonzero `STEP`.
- fixed-width formats such as `{F8.2}`. Use `{F}`, `{I}`, `{E}`, `{S}`, a
  date/time format, or an array of these.
- `~Other` content in LAS 3, Core with `version="2.0"`, or multiline text.

Known gaps: LAS 3 forbids `:`, `{`, `}` and `|` in parameter values, but the
writer quotes some of these and allows `:`, so avoid them. Text containing
double quotes may be rejected or lose its quotes.

## Development

Run the LAS tests, including the quick start above, from the repository root:

```shell
mise run python:test:las
```
