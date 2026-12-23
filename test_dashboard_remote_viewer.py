"""The dashboard opened from another machine: /video_feed answers 403 to any
client that is not the server machine itself (see vision_bridge.py), so the
page must say the video is local-only instead of waiting for it forever, and
must never request it. Reuses the Node harness of test_dashboard_signal_loss.
"""

import pytest

from test_dashboard_signal_loss import LIVE, NO_SIGNAL, run_dashboard

MESSAGE = "Video is only available on the server machine"


def video_requests(step):
    return [u for u in [step["src"], *step["fetched"]] if "video_feed" in u]


@pytest.mark.parametrize("hostname", ["192.168.0.20", "robot.lan"])
def test_remote_viewer_is_told_video_is_local_only(hostname):
    steps = run_dashboard([LIVE, NO_SIGNAL, LIVE], hostname=hostname)
    assert all(not video_requests(s) for s in steps), "/video_feed is 403 here"
    assert all(s["feedHidden"] for s in steps)
    assert all(s["videoText"] == MESSAGE for s in steps)
    # State, detections and lock still work from another machine.
    assert steps[-1]["detections"] == 1
    assert not steps[-1]["lockDisabled"]


# location.hostname gives an IPv6 loopback in brackets.
@pytest.mark.parametrize("hostname", ["localhost", "127.0.0.1", "[::1]"])
def test_local_viewer_still_gets_video(hostname):
    steps = run_dashboard([LIVE, NO_SIGNAL, LIVE], hostname=hostname)
    first, *_, last = steps
    assert "video_feed" in first["src"] and not first["feedHidden"]
    assert "video_feed" in last["src"] and last["src"] != first["src"]
    assert not last["feedHidden"]
    assert MESSAGE not in last["videoText"]
