# Team Hermes LAS

Read LAS 2.0 and 3.0 well-log files into [Polars](https://pola.rs/) DataFrames,
and write one data set from a DataFrame. The package handles the layouts Team
Hermes uses, not all of the CWLS LAS 2.0 (February 2017 update) and
[LAS 3.0](https://www.bc-er.ca/files/operations-documentation/Energy-Resource-Activity-Operations-Manual/Supporting-Documents/las3filestructure.pdf)
specifications. Neither reading nor writing certifies that a file conforms to LAS.

## Installation

The library only needs Polars 2 at runtime; `lasio` is used only for a test.

From the repository root, build and install the wheel into an activated Python
3.12+ environment:

```shell
mise run python:build
uv pip install team-hermes-packages-python/dist/team_hermes_las-*.whl
```

See the [Python workspace guide](../README.md) for development prerequisites.

## Quick start

Write a log and read it back:

```pycon
>>> import polars as pl
>>> from team_hermes.las import read_las, write_las_to_stream
>>> data = pl.DataFrame({"DEPTH": [100.0, 100.5], "PHIT": [0.1, None]})
>>> curves = {"DEPTH": {"unit": "m"}, "PHIT": {"unit": "v/v", "description": "Porosity"}}
>>> text = write_las_to_stream(data, null_value=-9999, curves=curves).getvalue()
>>> [section] = read_las(text.encode())
>>> section["data"].rows()
[(100.0, 0.1), (100.5, None)]
>>> section["curves"]["PHIT"]["unit"]
'v/v'

```

## Reading

`read_las(raw, file_path="")` takes the file contents as bytes and returns a
list of `LasSection` dicts, one per data section. Each has `data` (a DataFrame),
`curves` (column definitions keyed by column name) and `headers`.
`file_path` is only stored as `headers["file"]`. Errors raise `LasParseError`,
a subclass of `ValueError`.

`headers` holds `version`, `well`, `file`, and other header sections keyed by
the first word of their title, such as `Parameter`. Each item is a dict of
strings: `mnemonic`, `unit`, `value`, `description`, and in LAS 3 `format` and
`association` when present. A repeated mnemonic gets a key such as `BS:1`;
columns are named by these keys. `find_header_item(section["curves"], "gr")`
looks up an item by key regardless of case. LAS 2 `~Other` (under `other`) and
custom sections are plain text.

- The well `NULL` marker is read as null in every column. In LAS 3, empty
  fields are null too, but a quoted marker such as `"-9999"` stays text.
- LAS 2 columns are `Float64`.
- In LAS 3, the format sets the type: `{F}` and `{E}` give `Float64`, `{I}`
  gives `Int64` and `{S}` gives `String`. Dates such as `{DD/MM/YYYY}` give
  `Date`, and dates with times such as `{DD/MM/YYYY hh:mm}` give `Datetime`.
  Time-only and other formats stay text. A value that does not match its format
  raises `LasParseError`.
- Without a format, a column is `Int64` if every value is a 64-bit integer,
  `Float64` if every value is a number, and `String` otherwise.
- LAS 3 array elements stay separate columns, such as `NMR[1]`.

**LAS 2** (also used for `VERS` 1.2): data is whitespace-separated numbers, and
`DLM` is ignored. With `WRAP=YES`, samples are split by curve count, not by line.

**LAS 3**: `WRAP` must be `NO`, and `DLM` is `SPACE` (the default), `COMMA` or
`TAB`. Quotes protect delimiters, and empty `COMMA`/`TAB` fields mean `NULL`.
A data section uses the definition named after `|` in its title (`~Curve` for a
bare `~ASCII`), so data sections can share one. Each section holds only the
headers before its data section and does not name that section.

The reader parses rather than validates. It requires `~Version` first; LAS 2
also needs `~Well`, `~Curve` and one `~ASCII` section, and each LAS 3 data
section needs `~Well` and its definition before it. It does not check other
section order, required header lines, header-line associations, array numbering,
field widths, or the index (mnemonic, unit, missing values, order,
`STRT`/`STOP`/`STEP`), so check the index before joining on it. It accepts
UTF-8, Windows-1252 and Latin-1, and skips blank and comment lines anywhere in
data, where the specs are stricter.

## Writing

`write_las_to_stream(data, *, null_value, curves=None, well=None,
version_headers=None, parameters=None, other="", delimiter="SPACE", dataset_type="log",
version="3.0")` writes one unwrapped data set to an `io.StringIO`, with a curve
for each DataFrame column.

`curves`, `well`, `version_headers` and `parameters` are dicts keyed by column
or header name. Each item may set `mnemonic` (the key by default), `unit`,
`value`, `description`, `format` and `association`. For example, pass
`curves={"DATE": {"format": "MM/DD/YYYY"}}` to write month first.
Pass `version_headers=section["headers"]["version"]` to keep extra lines such
as `PROG`. The writer sets `VERS`, `WRAP` and `DLM` from the output settings.

| Arguments             | Output                                                            |
| --------------------- | ----------------------------------------------------------------- |
| defaults              | LAS 3.0 Log: `~Parameter`, `~Curve`, `~ASCII`                     |
| `dataset_type="core"` | LAS 3.0 Core: `~Core_Parameter`, `~Core_Definition`, `~Core_Data` |
| `version="2.0"`       | LAS 2.0 Log                                                       |

- `null_value` must be finite. It sets the well `NULL` and replaces missing
  values, empty strings and NaN. Use `None` for missing text, not `"-9999"`.
- A log's first column is its index and must be numeric, finite, not `NULL`,
  and strictly increasing or decreasing.
- The writer sets `STRT`, `STOP` and `STEP` from the first column, with `STEP=0`
  for irregular spacing. A Core table whose first column has text or `NULL`
  values gets `NULL` for `STRT` and `STOP`. It also adds empty standard well
  lines, such as `COMP` and `WELL`, when missing.
- LAS 2 uses CRLF line endings and LAS 3 uses LF; save with `newline=""` to keep
  them. LAS 2 numbers use plain decimal notation, as the spec allows no exponents.
- In LAS 3, a column without a format gets one from its type: `{I}` for
  integers, `{F}` for other numbers, `{DD/MM/YYYY}` for dates,
  `{DD/MM/YYYY hh:mm:ss}` for datetimes, `{hh:mm:ss}` for times and `{S}` for
  text. Pass dates directly or use strings that match the declared format.
  Text data is quoted, and header text when needed.
  Other header values, such as numeric lists, are written as given, so separate
  list items with the delimiter character.
- LAS 3 adds empty `LATI`, `LONG` and `GDAT` lines when missing (unless `X`,
  `Y`, `GDAT` and `HZCS` are set), and `LIC` when `CTRY` is `ca`.

The writer raises `LasWriteError`, a subclass of `ValueError`, for invalid or
ambiguous output, for example for:

- header fields that would break the line layout: whitespace, `.` or `:` in a
  mnemonic; whitespace or `:` in a unit; `:` in a description; or line breaks.
  LAS 3 also rejects `{`, `}` and `|` in these fields.
- LAS 2 rule violations: non-printable-ASCII output, an index not named `DEPT`,
  `DEPTH`, `TIME` or `INDEX`, a depth unit other than `M`, `F` or `FT`, or
  `STRT`/`STOP` that are not whole multiples of a nonzero `STEP`.
- fixed-width formats such as `{F8.2}`. Use `{F}`, `{I}`, `{E}`, `{S}`, a
  date/time format, or an array of these.
- `other` text in LAS 3, Core with `version="2.0"`, or multiline text.

Known gaps: LAS 3 forbids `:`, `{`, `}` and `|` in parameter values, but the
writer quotes some of these and allows `:`, so avoid them. Text containing
double quotes may be rejected or lose its quotes.

## Development

Run the LAS tests, including the quick start above, from the repository root:

```shell
mise run python:test:las
```
