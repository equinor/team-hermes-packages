import ast
import doctest
import json
import re
import tomllib
from pathlib import Path
from urllib.parse import unquote, urlsplit

import team_hermes
from team_hermes import las

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src" / "team_hermes"


def test_distribution_dependencies_and_typing():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert project["name"] == "team-hermes.las"
    assert project["dependencies"] == ["lasio>=0.32", "polars>=1.42,<2"]
    assert team_hermes.__file__ is None
    assert {path.name for path in SOURCE.iterdir() if path.name != "__pycache__"} == {"las"}
    assert (SOURCE / "las" / "py.typed").is_file()


def test_no_application_framework_or_sibling_imports():
    for source in SOURCE.rglob("*.py"):
        for node in ast.walk(ast.parse(source.read_text())):
            modules = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            assert not any(module.startswith(("wellcoredb", "team_hermes", "fastapi")) for module in modules), source


def test_public_api():
    from team_hermes.las.errors import LasParseError
    from team_hermes.las.reader import find_header_item, read_las
    from team_hermes.las.types import LasHeaderSection, LasSectionMeta
    from team_hermes.las.writer import write_las_to_stream

    assert set(las.__all__) == {"LasParseError", "read_las", "write_las_to_stream"}
    assert las.LasParseError is LasParseError
    assert las.read_las is read_las
    assert las.write_las_to_stream is write_las_to_stream
    assert issubclass(LasParseError, ValueError)
    assert find_header_item({"NULL": {"mnemonic": "NULL", "unit": "", "value": "-9999", "description": ""}}, "null")
    assert LasHeaderSection and LasSectionMeta


def test_package_registered_for_workspace_and_releases():
    workspace = tomllib.loads((ROOT.parent / "pyproject.toml").read_text())
    assert "las" in workspace["tool"]["uv"]["workspace"]["members"]
    assert "las/src" in workspace["tool"]["pyrefly"]["search-path"]
    repository = ROOT.parent.parent
    package_path = "team-hermes-packages-python/las"
    release = json.loads((repository / "release-please-config.json").read_text())["packages"][package_path]
    assert release["component"] == "team-hermes-las"
    assert release["release-type"] == "python"
    assert release["extra-files"] == [
        {
            "type": "toml",
            "path": "/team-hermes-packages-python/uv.lock",
            "jsonpath": "$.package[?(@.name.value == 'team-hermes-las')].version",
        }
    ]
    manifest = json.loads((repository / ".release-please-manifest.json").read_text())
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert manifest[package_path] == project["version"]


def test_readme_doctests() -> None:
    result = doctest.testfile(
        str(ROOT / "README.md"),
        module_relative=False,
        encoding="utf-8",
        raise_on_error=True,
    )
    assert result.attempted > 0


def test_readme_links_resolve():
    for target in re.findall(r"\[[^\]]*\]\(([^\s)]+)\)", (ROOT / "README.md").read_text()):
        parsed = urlsplit(target)
        if parsed.scheme or not parsed.path:
            continue
        assert (ROOT / unquote(parsed.path)).exists(), target
