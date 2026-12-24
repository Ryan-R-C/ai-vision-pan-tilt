"""Runs the dashboard's own <script> in Node against a fake page and a scripted
/state, to check the aim-part selector: it follows /state's aim_part, and
choosing a part sends PUT /aim/<part> and refreshes. Same approach as
test_dashboard_targets.py; skipped where Node is missing."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

DASHBOARD = Path(__file__).parent / "dashboard" / "index.html"

HARNESS = r"""
const [stateJson, choose] = [process.argv[1], process.argv[2]];
function el(tag) {
  const e = { tag, style: {}, className: '', textContent: '', disabled: false,
              src: '', title: '', value: '', children: [], onclick: null,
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
(async () => {
  eval(require('fs').readFileSync(0, 'utf8'));
  await new Promise(r => setTimeout(r, 0));  // the initial pollState()
  const aim = page['aim-part'].value;
  const target = page['target-id'].textContent;
  const before = fetched.length;
  if (choose) await setAim(choose);
  console.log(JSON.stringify({ aim, target, sent: fetched.slice(before) }));
})();
"""


def state(aim_part="body", primary_aim=None):
    primary = None
    if primary_aim is not None:
        primary = {"present": True, "label": "person", "kind": "person",
                   "confidence": 0.9, "track_id": 3, "cx": 0.5, "cy": 0.5,
                   "aim": primary_aim}
    return {
        "timestamp": 1000.0, "frame_width": 640, "frame_height": 480,
        "fps": 15.0, "locked_track_id": None, "aim_part": aim_part,
        "detections": [primary] if primary else [], "primary_target": primary,
    }


def run(st, choose=""):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    html = DASHBOARD.read_text(encoding="utf-8")
    script = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
    out = subprocess.run(
        [node, "-e", HARNESS, json.dumps(st), choose],
        input=script, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_selector_follows_state_aim_part():
    assert run(state("hips"))["aim"] == "hips"


def test_choosing_a_part_puts_it_and_refreshes():
    sent = run(state(), choose="head")["sent"]
    assert sent[0] == "PUT /aim/head"
    assert "GET /state" in sent[1:]


def test_target_card_shows_part_in_use():
    assert run(state("head", primary_aim="head"))["target"] == "Auto: #3 · head"
    # Fallback to the box center is shown too.
    assert run(state("head", primary_aim="body"))["target"] == "Auto: #3 · body"


def test_selector_offers_every_part():
    html = DASHBOARD.read_text(encoding="utf-8")
    select = re.search(r'<select id="aim-part"[^>]*>(.*?)</select>', html, re.S)
    assert select, "no <select id=\"aim-part\"> in the dashboard"
    values = re.findall(r'<option value="(\w+)"', select.group(1))
    assert values == ["body", "head", "shoulders", "hips", "hands"]
