"""The hashes in docs/spec/02-rules.md match the files they index.

docs/spec/02-rules.md is what the owner approves at Trama's spec gate. It
lists each rule source with its sha256; a rule change must update that hash
in the same commit, which reopens the gate. This test makes a forgotten hash
fail CI instead of letting a rule change slip past the gate.
"""

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INDEX = ROOT / "docs" / "spec" / "02-rules.md"
ROW = re.compile(r"^\|\s*`([^`]+)`\s*\|[^|]*\|\s*`([0-9a-f]{64})`\s*\|\s*$", re.M)


def indexed_sources():
    return ROW.findall(INDEX.read_text(encoding="utf-8"))


def test_index_lists_the_rules_and_the_contract():
    paths = [path for path, _ in indexed_sources()]
    assert paths == sorted(set(paths), key=paths.index), f"a source is listed twice: {paths}"
    assert {"docs/spec/rules.md", "docs/api.md"} <= set(paths), paths


def test_every_indexed_hash_matches_its_file():
    stale = []
    for path, recorded in indexed_sources():
        actual = hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
        if actual != recorded:
            stale.append(f"{path}: index has {recorded[:12]}..., file is {actual[:12]}...")
    assert not stale, (
        "docs/spec/02-rules.md is out of date. Update the hash in the same commit "
        "(sha256sum <file>); that reopens the spec gate:\n" + "\n".join(stale)
    )


def test_rules_have_unique_sequential_ids():
    text = (ROOT / "docs" / "spec" / "rules.md").read_text(encoding="utf-8")
    ids = [int(n) for n in re.findall(r"^## RN-(\d{3}):", text, re.M)]
    assert ids == list(range(1, len(ids) + 1)), f"RN headings must be RN-001, RN-002, ...: {ids}"
