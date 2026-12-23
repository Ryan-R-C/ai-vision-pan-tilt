"""Runs the dashboard's own <script> in Node against a fake page and a scripted
/state, to check the multi-target list: what each row shows, its order, and
which request its button sends. Needs only the `node` binary; the tests are
skipped where Node is missing."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

DASHBOARD = Path(__file__).parent / "dashboard" / "index.html"

HARNESS = r"""
const [stateJson, clickRow] = [process.argv[1], Number(process.argv[2])];
function el(tag) {
  const e = { tag, style: {}, className: '', textContent: '', disabled: false,
              src: '', title: '', children: [], onclick: null,
              appendChild(c) { this.children.push(c); return c; } };
  let html = '';
  Object.defineProperty(e, 'innerHTML', {
    get() { return html; },
    set(v) { html = v; if (v === '') e.children = []; },
  });
  return e;
}
const page = {};
global.document = {
  getElementById(id) { return page[id] || (page[id] = el('div')); },
  createElement(tag) { return el(tag); },
};
global.location = { hostname: 'localhost' };
global.setInterval = () => 0;
const fetched = [];
global.fetch = async (url, opts) => {
  fetched.push(`${(opts && opts.method) || 'GET'} ${url}`);
  return { ok: true, status: 200, json: async () => JSON.parse(stateJson) };
};
function text(e) { return [e.textContent, ...e.children.map(text)].join(' '); }
function buttons(e) {
  return (e.tag === 'button' ? [e] : []).concat(...e.children.map(buttons));
}
(async () => {
  eval(require('fs').readFileSync(0, 'utf8'));
  await new Promise(r => setTimeout(r, 0));  // the initial pollState()
  const list = page['detection-list'];
  const rows = list.children.map(r => ({
    className: r.className,
    text: text(r).replace(/\s+/g, ' ').trim(),
    buttons: buttons(r).map(b => ({ text: b.textContent, disabled: b.disabled })),
  }));
  const before = fetched.length;
  if (clickRow >= 0) {
    const b = buttons(list.children[clickRow])[0];
    await b.onclick({ stopPropagation() {} });
    await new Promise(r => setTimeout(r, 0));
  }
  console.log(JSON.stringify({ rows, clicked: fetched.slice(before) }));
})();
"""


def det(track_id, label="person", kind="person", confidence=0.9):
    return {"present": True, "label": label, "kind": kind,
            "confidence": confidence, "track_id": track_id,
            "cx": 0.5, "cy": 0.5}


def state(detections, primary=None, locked=None):
    return {
        "timestamp": 1000.0, "frame_width": 640, "frame_height": 480,
        "fps": 15.0, "locked_track_id": locked,
        "detections": detections, "primary_target": primary,
    }


def run(st, click_row=-1):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    html = DASHBOARD.read_text(encoding="utf-8")
    script = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
    out = subprocess.run(
        [node, "-e", HARNESS, json.dumps(st), str(click_row)],
        input=script, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_rows_show_label_id_kind_and_confidence():
    dog = det(7, label="dog", kind="animal", confidence=0.42)
    rows = run(state([dog]))["rows"]
    assert len(rows) == 1
    for part in ("dog", "#7", "animal", "42%"):
        assert part in rows[0]["text"]


def test_locked_target_first_then_primary_then_by_confidence():
    low, high, primary, locked = det(1, confidence=0.3), det(2, confidence=0.8), \
        det(3, confidence=0.5), det(4, confidence=0.4)
    rows = run(state([low, high, primary, locked], primary=locked, locked=4))["rows"]
    order = [re.search(r"#(\d+)", r["text"]).group(1) for r in rows]
    assert order == ["4", "2", "3", "1"]

    rows = run(state([low, high, primary], primary=primary))["rows"]
    order = [re.search(r"#(\d+)", r["text"]).group(1) for r in rows]
    assert order == ["3", "2", "1"]


def test_primary_and_locked_rows_are_marked():
    a, b = det(1), det(2)
    rows = run(state([a, b], primary=a, locked=1))["rows"]
    assert "selected" in rows[0]["className"]
    assert "Locked" in rows[0]["text"]
    assert "selected" not in rows[1]["className"]

    rows = run(state([a, b], primary=a))["rows"]
    assert "primary" in rows[0]["className"]
    assert "Auto" in rows[0]["text"]


def test_row_button_locks_that_target_and_refreshes():
    out = run(state([det(1), det(5, confidence=0.95)], primary=det(5)), click_row=1)
    assert out["clicked"][0] == "POST /target/1"
    assert "GET /state" in out["clicked"][1:]


def test_locked_row_button_unlocks():
    out = run(state([det(1), det(2)], primary=det(1), locked=1), click_row=0)
    assert out["rows"][0]["buttons"][0]["text"] == "Unlock"
    assert out["clicked"][0] == "DELETE /target"


def test_locked_target_out_of_view_still_listed_with_unlock():
    out = run(state([det(2)], primary=None, locked=9), click_row=0)
    first = out["rows"][0]
    assert "#9" in first["text"] and "not in view" in first["text"]
    assert first["buttons"][0]["text"] == "Unlock"
    assert out["clicked"][0] == "DELETE /target"


def test_empty_list_says_no_detections():
    rows = run(state([]))["rows"]
    assert len(rows) == 1
    assert "No detections" in rows[0]["text"]
    assert rows[0]["buttons"] == []


def test_track_id_zero_counts_as_a_target():
    zero = det(0)
    rows = run(state([zero], primary=zero))["rows"]
    assert "Auto" in rows[0]["text"]


def test_labels_are_not_parsed_as_html():
    html = DASHBOARD.read_text(encoding="utf-8")
    script = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
    # innerHTML is only ever used to clear the list; rows use textContent.
    assignments = re.findall(r"innerHTML\s*=\s*([^;]+);", script)
    assert assignments and all(v.strip() == "''" for v in assignments), assignments
