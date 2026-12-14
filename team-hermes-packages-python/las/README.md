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
The reader honors `DLM` (`SPACE`, `COMMA`, or `TAB`) in both LAS 2 and LAS 3.
If `DLM` is absent, the reader uses `SPACE`.
Empty comma- or tab-delimited data fields are read as that marker; space-
delimited data must use the marker explicitly. Use the matching section's well
`NULL` header to replace it if you need Polars nulls. In LAS 3 text columns, an
unquoted marker becomes a null, while a quoted marker stays text.

## Writing

`write_las_to_stream` takes a populated `lasio.LASFile` and returns a text
stream (`io.StringIO`). Pass a `null_value` that matches the well `NULL`
header. The default output is LAS 3.0 Log. Set `dataset_type="core"` for LAS 3.0
Core, or `version="2.0"` for LAS 2.0 Log.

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

- Reading returns tables and metadata, not a document you can write back
  unchanged. LAS 3 array elements remain separate columns, and the reader does
  not validate full LAS 3 conformance.
- When writing LAS 3 Log, the first curve is the index. It must have no missing
  values and must be strictly increasing or strictly decreasing.
- The LAS 3 writer rejects values that would lose precision or exceed a declared
  field width. It also rejects nonempty `~Other` content rather than dropping it.

## Development

Run the LAS tests, including the example above, from the repository root:

```shell
mise run python:test:las
```
