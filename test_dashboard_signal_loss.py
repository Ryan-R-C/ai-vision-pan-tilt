"""Runs the dashboard's own <script> in Node against a fake page and a
scripted /state, to check what the viewer sees when the camera signal drops
and comes back. Needs only the `node` binary (present on GitHub's
ubuntu-latest runners); the test is skipped where Node is missing."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

DASHBOARD = Path(__file__).parent / "dashboard" / "index.html"

HARNESS = r"""
const responses = JSON.parse(process.argv[1]);
function el() {
  const e = { style: {}, textContent: '', disabled: false, src: '', children: [],
              appendChild(c) { this.children.push(c); } };
  let html = '';
  Object.defineProperty(e, 'innerHTML', {
    get() { return html; },
    set(v) { html = v; if (v === '') e.children = []; },
  });
  return e;
}
const page = {};
global.document = {
  getElementById(id) { return page[id] || (page[id] = el()); },
  createElement() { return el(); },
};
// The <img> starts with whatever src the HTML gives it.
page['camera-feed'] = Object.assign(el(), { src: process.argv[2] });
global.location = { hostname: process.argv[3] };  // where the page was opened from
// GET /aim has its own fixed answer and does not use up a scripted /state.
const aimResponse = JSON.parse(process.argv[4]);
let aimCall = 0;
// The selector starts with the HTML's default option.
page['aim-part'] = Object.assign(el(), { value: 'body' });
global.setInterval = () => 0;  // polls are driven by hand below, 500 ms apart
let clock = 1700000000000;
Date.now = () => clock;
let call = 0;
const fetched = [];
global.fetch = async (url) => {
  fetched.push(String(url));
  // GET /aim takes a fixed response, or the next of a list (the last repeats).
  const r = String(url).startsWith('/aim')
    ? (Array.isArray(aimResponse) ? aimResponse[Math.min(aimCall++, aimResponse.length - 1)]
                                  : aimResponse)
    : responses[Math.min(call++, responses.length - 1)];
  if (r === 'down') throw new TypeError('Failed to fetch');
  return { ok: r.status === 200, status: r.status, json: async () => r.body };
};
const steps = [];
(async () => {
  eval(require('fs').readFileSync(0, 'utf8'));
  await new Promise(r => setTimeout(r, 0));  // the initial loadAim() and pollState()
  for (;;) {
    const f = page['camera-feed'];
    steps.push({
      status: page['target-status'].textContent,
      src: f.src,
      feedHidden: f.style.display === 'none',
      lockDisabled: page['btn-lock'].disabled,
      detections: page['detection-list'].children.length,
      targetId: page['target-id'].textContent,
      videoText: page['video-empty'].textContent,
      aim: page['aim-part'].value,
      fetched: fetched.slice(),
    });
    if (call >= responses.length) break;
    clock += 500;
    await pollState();
  }
  console.log(JSON.stringify(steps));
})();
"""

def live(timestamp):
    target = {"is_person": True, "label": "person", "kind": "person",
              "confidence": 0.9, "track_id": 3, "x": 0.5, "y": 0.5}
    return {
        "status": 200,
        "body": {
            "timestamp": timestamp, "frame_width": 640, "frame_height": 480,
            "fps": 15.0, "locked_track_id": None,
            "detections": [target], "primary_target": target,
        },
    }


LIVE = live(1000.0)
NO_SIGNAL = {"status": 503, "body": {"error": "Camera signal lost"}}
PARTS = ["body", "head", "shoulders", "hips", "hands"]


def aim(part="body"):
    return {"status": 200, "body": {"aim_part": part, "parts": PARTS}}


def run_dashboard(responses, hostname="localhost", aim_response=None):
    """Each /state request takes the next scripted response (the last one
    repeats); GET /aim gets `aim_response` (default: aim part body), or, if
    it is a list, the next item of it on each request (the last repeats)."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    html = DASHBOARD.read_text(encoding="utf-8")
    script = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
    img = re.search(r'<img[^>]*id="camera-feed"[^>]*>', html).group(0)
    src = re.search(r'\ssrc="([^"]*)"', img)
    out = subprocess.run(
        [node, "-e", HARNESS, json.dumps(responses), src.group(1) if src else "",
         hostname, json.dumps(aim_response or aim())],
        input=script, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_video_restarts_after_camera_signal_returns():
    steps = run_dashboard([LIVE, NO_SIGNAL, NO_SIGNAL, LIVE])
    live_before, *_, live_after = steps
    assert "video_feed" in live_before["src"]
    # /video_feed closes its stream once frames are stale, so the page has to
    # open a new one (new src) when the signal comes back, or it stays frozen.
    assert "video_feed" in live_after["src"]
    assert live_after["src"] != live_before["src"]
    assert not live_after["feedHidden"]


def test_video_restarts_after_server_restart():
    steps = run_dashboard([LIVE, "down", "down", LIVE])
    assert steps[-1]["src"] != steps[0]["src"]
    assert not steps[-1]["feedHidden"]


def test_video_restarts_after_short_outage_between_polls():
    # A drop just over 2 s can start and end between two polls, so /state
    # never answers 503, yet /video_feed has already closed its stream. The
    # jump in the frame timestamp is the only trace the page gets of it.
    steps = run_dashboard([live(1000.0), live(1000.5), live(1003.0)])
    assert steps[-1]["src"] != steps[0]["src"]
    assert not steps[-1]["feedHidden"]


def test_video_is_not_reopened_while_frames_keep_coming():
    steps = run_dashboard([live(1000.0), live(1000.5), live(1001.0), live(1001.5)])
    assert len({step["src"] for step in steps}) == 1


def test_signal_loss_clears_stale_view():
    steps = run_dashboard([LIVE, NO_SIGNAL])
    assert steps[0]["detections"] == 1 and not steps[0]["lockDisabled"]
    lost = steps[-1]
    assert lost["feedHidden"], "last frame must not stay on screen"
    assert lost["detections"] == 0, "old detections must not stay listed"
    assert lost["lockDisabled"]
    assert "Auto: #3" not in lost["targetId"]


def test_server_down_and_camera_lost_read_differently():
    camera = run_dashboard([LIVE, NO_SIGNAL])[-1]["status"]
    server = run_dashboard([LIVE, "down"])[-1]["status"]
    assert camera != server
