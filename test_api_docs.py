"""Checks that docs/api.md keeps up with the HTTP API in vision_bridge.py,
and that AGENTS.md and README.md name every test file.

Reads the files as text, so it needs neither Flask nor OpenCV and
runs anywhere pytest does."""

import re
from pathlib import Path

ROOT = Path(__file__).parent
SOURCE = (ROOT / "vision_bridge.py").read_text(encoding="utf-8")
DOCS = (ROOT / "docs" / "api.md").read_text(encoding="utf-8")

ROUTE_RE = re.compile(r"""\.route\(\s*["']([^"']+)["']""")


def documented_form(path):
    """Flask's `/target/<int:track_id>` is written `/target/{track_id}` in the docs."""
    return re.sub(r"<(?:\w+:)?(\w+)>", r"{\1}", path)


def test_routes_are_found():
    routes = ROUTE_RE.findall(SOURCE)
    assert "/state" in routes
    assert len(routes) >= 5


def test_every_route_has_a_heading_in_docs():
    headings = re.findall(r"^##\s+(?:GET|POST|DELETE|PUT|PATCH)\s+(\S+)\s*$", DOCS, re.M)
    missing = [p for p in ROUTE_RE.findall(SOURCE) if documented_form(p) not in headings]
    assert not missing, f"routes without a section in docs/api.md: {missing}"


def test_every_route_appears_in_docs():
    missing = [p for p in ROUTE_RE.findall(SOURCE) if documented_form(p) not in DOCS]
    assert not missing, f"routes not mentioned in docs/api.md: {missing}"


def test_state_fields_are_documented():
    block = re.search(r"def _state_to_dict.*?return \{(.*?)\n        \}", SOURCE, re.S)
    assert block, "could not find _state_to_dict in vision_bridge.py"
    fields = re.findall(r'"(\w+)":', block.group(1))
    assert "locked_track_id" in fields
    missing = [f for f in fields if f"`{f}`" not in DOCS]
    assert not missing, f"/state fields not documented: {missing}"


def test_state_error_bodies_are_documented():
    for body in re.findall(r'jsonify\(\{"error": "([^"]+)"\}\)', SOURCE):
        assert body in DOCS, f"error body not documented: {body!r}"


def test_every_test_file_is_listed_in_agents_md_and_readme():
    agents_text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    readme_text = (ROOT / "README.md").read_text(encoding="utf-8")
    # Only the file lists count, not mentions elsewhere in the prose.
    agents = re.search(r"^## Layout\n(.*?)^## ", agents_text, re.S | re.M).group(1)
    readme = re.search(r"^## Project layout\n.*?```\n(.*?)```", readme_text, re.S | re.M).group(1)
    names = sorted(p.name for p in ROOT.glob("test_*") if p.suffix in (".py", ".cpp"))
    assert "test_api_docs.py" in names
    missing_agents = [n for n in names if f"`{n}`" not in agents]
    missing_readme = [n for n in names if n not in readme]
    assert not missing_agents, f"test files not in AGENTS.md's Layout: {missing_agents}"
    assert not missing_readme, f"test files not in README.md's project tree: {missing_readme}"
