"""Runs the dashboard's own <script> in Node against a fake page and a scripted
/state, to check the aim-part selector: it follows /state's aim_part, it is
set from GET /aim at load (so it is right while /state answers 503), and
choosing a part sends PUT /aim/<part> and refreshes. Same approach as
test_dashboard_targets.py; skipped where Node is missing."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from test_dashboard_signal_loss import LIVE, NO_SIGNAL, aim, run_dashboard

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


def test_selector_set_from_get_aim_before_first_frame():
    # Started with --aim head: /state is 503 until the first frame, so only
    # GET /aim can tell the page the part in use.
    steps = run_dashboard([NO_SIGNAL, NO_SIGNAL], aim_response=aim("head"))
    assert all(s["aim"] == "head" for s in steps)
    assert steps[0]["status"] == "Camera signal lost"


def test_selector_set_from_get_aim_during_signal_loss_after_reload():
    steps = run_dashboard([NO_SIGNAL, LIVE], aim_response=aim("hips"))
    assert steps[0]["aim"] == "hips"
    # The signal-loss view is unchanged: no detections, no lock.
    assert steps[0]["feedHidden"] and steps[0]["lockDisabled"]
    assert steps[0]["detections"] == 0


@pytest.mark.parametrize("failure", ["down", {"status": 500, "body": {}}])
def test_get_aim_failure_keeps_default_and_polling_goes_on(failure):
    steps = run_dashboard([NO_SIGNAL, LIVE], aim_response=failure)
    assert all(s["aim"] == "body" for s in steps)
    assert steps[0]["status"] == "Camera signal lost"
    assert steps[-1]["detections"] == 1, "polling must go on after GET /aim fails"


def test_get_aim_is_requested_once_at_load():
    steps = run_dashboard([NO_SIGNAL, NO_SIGNAL, LIVE, LIVE],
                          aim_response=aim("head"))
    fetched = steps[-1]["fetched"]
    assert fetched.count("/aim") == 1
    assert fetched.count("/state") == 4


# The bridge is down when the page loads, so the GET /aim at load fails.
# Once the server answers again, the page reads GET /aim one more time.

def test_selector_read_again_when_the_server_comes_back():
    steps = run_dashboard(["down", "down", NO_SIGNAL, NO_SIGNAL],
                          aim_response=["down", aim("head")])
    assert steps[0]["status"] == "Server offline"
    assert steps[-1]["aim"] == "head"
    assert steps[-1]["status"] == "Camera signal lost"


def test_get_aim_retried_once_per_recovery_not_on_every_poll():
    steps = run_dashboard(["down", "down", NO_SIGNAL, NO_SIGNAL, NO_SIGNAL],
                          aim_response=["down", aim("hips")])
    fetched = steps[-1]["fetched"]
    assert fetched.count("/aim") == 2  # at load, then once when the server is back
    assert steps[-1]["aim"] == "hips"


def test_no_retry_while_the_server_stays_down():
    steps = run_dashboard(["down", "down", "down"], aim_response=["down", aim("head")])
    assert steps[-1]["fetched"].count("/aim") == 1
    assert steps[-1]["aim"] == "body"


def test_no_retry_after_get_aim_already_succeeded():
    steps = run_dashboard([NO_SIGNAL, "down", NO_SIGNAL, NO_SIGNAL],
                          aim_response=aim("head"))
    assert steps[-1]["fetched"].count("/aim") == 1
    assert steps[-1]["aim"] == "head"


def test_state_answer_wins_over_the_retried_get_aim():
    with_aim = json.loads(json.dumps(LIVE))
    with_aim["body"]["aim_part"] = "shoulders"
    steps = run_dashboard(["down", with_aim, with_aim], aim_response=["down", aim("head")])
    assert steps[-1]["aim"] == "shoulders"


def test_failed_retry_not_repeated_on_every_poll():
    steps = run_dashboard(["down", NO_SIGNAL, NO_SIGNAL, NO_SIGNAL],
                          aim_response=["down", {"status": 500, "body": {}}])
    assert steps[-1]["fetched"].count("/aim") == 2


def test_no_retry_once_state_gave_aim():
    with_aim = json.loads(json.dumps(LIVE))
    with_aim["body"]["aim_part"] = "shoulders"
    steps = run_dashboard([with_aim, "down", with_aim, with_aim],
                          aim_response={"status": 500, "body": {}})
    assert steps[-1]["fetched"].count("/aim") == 1
