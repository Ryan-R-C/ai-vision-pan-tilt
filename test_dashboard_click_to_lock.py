"""Runs the dashboard's own <script> in Node against a fake page and a scripted
/state, to check click-to-lock on the video: where the clickable boxes land
over the letterboxed image, which request a click sends, and when the overlay
is cleared. Needs only the `node` binary; the tests are skipped where Node is
missing."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

DASHBOARD = Path(__file__).parent / "dashboard" / "index.html"

HARNESS = r"""
const cfg = JSON.parse(process.argv[1]);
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
page['camera-feed'] = Object.assign(el('img'), {
  clientWidth: 1600, clientHeight: 900, naturalWidth: 640, naturalHeight: 480,
}, cfg.feed || {});
global.location = { hostname: cfg.hostname || 'localhost' };
global.setInterval = () => 0;  // polls are driven by hand below
let call = 0;
const fetched = [];
global.fetch = async (url, opts) => {
  fetched.push(`${(opts && opts.method) || 'GET'} ${url}`);
  // GET /aim (read once at load) and the lock requests have their own fixed
  // answers and do not use up a scripted /state.
  if (url === '/aim') return { ok: true, status: 200, json: async () => ({ aim_part: 'body' }) };
  if (url !== '/state') return { ok: true, status: 200, json: async () => ({}) };
  const r = cfg.responses[Math.min(call++, cfg.responses.length - 1)];
  return { ok: r.status === 200, status: r.status, json: async () => r.body };
};
const tick = () => new Promise(r => setTimeout(r, 0));
function overlay() {
  const o = page['video-overlay'];
  return {
    display: o.style.display,
    boxes: o.children.map(b => ({
      className: b.className, title: b.title,
      left: b.style.left, top: b.style.top,
      width: b.style.width, height: b.style.height,
    })),
  };
}
(async () => {
  eval(require('fs').readFileSync(0, 'utf8'));
  await tick();  // the initial loadAim() and pollState()
  const out = { exprs: (cfg.exprs || []).map(x => eval(x)), steps: [] };
  out.steps.push({ overlay: overlay(), fetched: fetched.slice() });
  for (const action of cfg.actions || []) {
    const before = fetched.length;
    if (action === 'poll') await pollState();
    else if (action === 'feedError') onFeedError();
    else if (action.startsWith('click:')) {
      const box = page['video-overlay'].children[Number(action.slice(6))];
      await box.onclick({ stopPropagation() {} });
    }
    await tick();
    out.steps.push({ overlay: overlay(), fetched: fetched.slice(before) });
  }
  console.log(JSON.stringify(out));
})();
"""


def det(track_id, bbox, present=True):
    return {"present": present, "label": "person", "kind": "person",
            "confidence": 0.9, "track_id": track_id,
            "cx": 0.5, "cy": 0.5, "bbox": bbox}


def live(detections, locked=None, frame=(640, 480)):
    return {"status": 200, "body": {
        "timestamp": 1000.0, "frame_width": frame[0], "frame_height": frame[1],
        "fps": 15.0, "locked_track_id": locked,
        "detections": detections,
        "primary_target": detections[0] if detections else None,
    }}


NO_SIGNAL = {"status": 503, "body": {"error": "Camera signal lost"}}
LIVE = live([det(3, [0.25, 0.5, 0.75, 1.0])])


def run(responses=(LIVE,), actions=(), exprs=(), feed=None, hostname="localhost"):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    html = DASHBOARD.read_text(encoding="utf-8")
    script = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
    cfg = {"responses": list(responses), "actions": list(actions),
           "exprs": list(exprs), "feed": feed or {}, "hostname": hostname}
    out = subprocess.run(
        [node, "-e", HARNESS, json.dumps(cfg)],
        input=script, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def rect(left, top, width, height):
    return {"left": left, "top": top, "width": width, "height": height}


def px(box):
    return tuple(float(box[k].removesuffix("px"))
                 for k in ("left", "top", "width", "height"))


def test_fit_contain_matches_object_fit_contain():
    got = run(exprs=[
        "fitContain(1600, 900, 640, 480)",
        "fitContain(1600, 900, 1920, 1080)",
        "fitContain(400, 900, 640, 480)",
        "fitContain(0, 900, 640, 480)",
        "fitContain(1600, 900, 0, 0)",
        "fitContain(1600, 900, undefined, 480)",
    ])["exprs"]
    assert got[0] == rect(200, 0, 1200, 900)  # pillarbox
    assert got[1] == rect(0, 0, 1600, 900)    # exact fit
    assert got[2] == rect(0, 300, 400, 300)   # letterbox
    assert got[3:] == [None, None, None]


def test_bbox_to_rect_scales_and_clamps():
    fit = "{left: 200, top: 0, width: 1200, height: 900}"
    got = run(exprs=[
        f"bboxToRect([0.25, 0.5, 0.75, 1], {fit})",
        f"bboxToRect([-0.1, 0, 1.2, 0.5], {fit})",
        f"bboxToRect(null, {fit})",
        f"bboxToRect([0.1, 0.2, 0.3], {fit})",
        f"bboxToRect([0.1, 0.2, 'x', 0.4], {fit})",
        "bboxToRect([0.1, 0.2, 0.3, 0.4], null)",
        f"bboxToRect([0.6, 0.6, 0.4, 0.4], {fit}).width",
    ])["exprs"]
    assert got[0] == rect(500, 450, 600, 450)
    assert got[1] == rect(200, 0, 1200, 450)
    assert got[2:6] == [None, None, None, None]
    assert got[6] == 0


def test_one_box_per_detection_at_the_right_place():
    st = live([det(1, [0.25, 0.5, 0.75, 1.0]), det(2, [0, 0, 0.5, 0.5])])
    ov = run([st])["steps"][0]["overlay"]
    assert ov["display"] == "block"
    assert [px(b) for b in ov["boxes"]] == [(500, 450, 600, 450), (200, 0, 600, 450)]
    assert [b["title"] for b in ov["boxes"]] == ["Lock #1", "Lock #2"]


def test_detections_without_box_or_id_or_presence_get_no_box():
    st = live([det(1, None), det(2, [0, 0, 1, 1], present=False),
               det(None, [0, 0, 1, 1]), {**det(4, [0, 0, 1, 1])}])
    del st["body"]["detections"][0]["bbox"]
    ov = run([st])["steps"][0]["overlay"]
    assert [b["title"] for b in ov["boxes"]] == ["Lock #4"]


def test_no_drawable_detection_keeps_overlay_hidden():
    ov = run([live([det(1, None)])])["steps"][0]["overlay"]
    assert ov["boxes"] == [] and ov["display"] == "none"


def test_image_size_falls_back_to_state_frame_size():
    st = live([det(1, [0.25, 0.5, 0.75, 1.0])])
    ov = run([st], feed={"naturalWidth": 0, "naturalHeight": 0})["steps"][0]["overlay"]
    assert px(ov["boxes"][0]) == (500, 450, 600, 450)  # 640x480 from /state


def test_click_unlocked_box_locks_it():
    st = live([det(7, [0.1, 0.1, 0.4, 0.9]), det(8, [0.5, 0.1, 0.9, 0.9])])
    steps = run([st, st], actions=["click:0"])["steps"]
    assert steps[0]["overlay"]["boxes"][0]["className"] == "bbox-hit"
    assert steps[1]["fetched"][:2] == ["POST /target/7", "GET /state"]


def test_click_locked_box_unlocks_it():
    st = live([det(7, [0.1, 0.1, 0.4, 0.9]), det(8, [0.5, 0.1, 0.9, 0.9])], locked=7)
    steps = run([st, st], actions=["click:0"])["steps"]
    boxes = steps[0]["overlay"]["boxes"]
    assert "locked" in boxes[0]["className"].split()
    assert "locked" not in boxes[1]["className"].split()
    assert boxes[0]["title"] == "Unlock #7"
    assert steps[1]["fetched"][:2] == ["DELETE /target", "GET /state"]


def test_signal_loss_clears_overlay():
    steps = run([LIVE, NO_SIGNAL], actions=["poll"])["steps"]
    assert len(steps[0]["overlay"]["boxes"]) == 1
    assert steps[1]["overlay"] == {"display": "none", "boxes": []}


def test_remote_viewer_never_gets_boxes():
    steps = run([LIVE, LIVE], actions=["poll"], hostname="192.168.0.20")["steps"]
    assert all(s["overlay"]["boxes"] == [] for s in steps)


def test_feed_error_clears_overlay():
    steps = run([LIVE], actions=["feedError"])["steps"]
    assert len(steps[0]["overlay"]["boxes"]) == 1
    assert steps[1]["overlay"] == {"display": "none", "boxes": []}


def test_markup_wires_overlay_and_feed_error():
    # The harness calls onFeedError() and reads #video-overlay by hand, so
    # check that the page itself does the same.
    html = DASHBOARD.read_text(encoding="utf-8")
    wrapper = re.search(r'<div class="video-wrapper">(.*?)\n            </div>', html, re.S)
    assert wrapper, "no .video-wrapper in the dashboard"
    assert 'id="video-overlay"' in wrapper.group(1)
    img = re.search(r'<img id="camera-feed"[^>]*>', html).group(0)
    assert 'onerror="onFeedError()"' in img


def test_inner_html_is_only_ever_cleared():
    # Boxes and rows are built with createElement/textContent only.
    script = re.search(r"<script>(.*?)</script>",
                       DASHBOARD.read_text(encoding="utf-8"), re.S).group(1)
    assignments = re.findall(r"innerHTML\s*=\s*([^;]*);", script)
    assert assignments and all(a.strip() == "''" for a in assignments)


def test_boxes_appear_on_the_first_poll_when_the_feed_starts_hidden():
    """In the page the <img> starts display:none and is shown by startVideo()
    after updateState(); the boxes must still be drawn on that first poll."""
    st = live([det(1, [0.25, 0.5, 0.75, 1.0])])
    ov = run([st], feed={"style": {"display": "none"}})["steps"][0]["overlay"]
    assert ov["display"] == "block"
    assert [px(b) for b in ov["boxes"]] == [(500, 450, 600, 450)]
