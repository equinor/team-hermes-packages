import doctest
import json
import re
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path
from urllib.parse import unquote, urlsplit

from team_hermes import las

ROOT = Path(__file__).resolve().parents[1]


def test_installed_package_exposes_typing_marker() -> None:
    assert files(las).joinpath("py.typed").is_file()


def test_installed_version_matches_release_manifest() -> None:
    manifest = json.loads((ROOT.parent.parent / ".release-please-manifest.json").read_text())
    assert version("team-hermes.las") == manifest["team-hermes-packages-python/las"]


def test_readme_doctests() -> None:
    result = doctest.testfile(
        str(ROOT / "README.md"),
        module_relative=False,
        encoding="utf-8",
        raise_on_error=True,
    )
    assert result.attempted > 0


def test_readme_links_resolve() -> None:
    for target in re.findall(r"\[[^\]]*\]\(([^\s)]+)\)", (ROOT / "README.md").read_text()):
        parsed = urlsplit(target)
        if parsed.scheme or not parsed.path:
            continue
        assert (ROOT / unquote(parsed.path)).exists(), target
