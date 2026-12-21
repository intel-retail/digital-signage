#!/usr/bin/env python3
#
# Apache v2 license
# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0
#
"""Publish the detection video and the generated ad side by side as one RTSP stream.

Headless demos (make demo with no screen or HEADLESS=1) have no browser to show the ads, so this
service plays the browser's part: it asks the web UI for the current ad the way a browser tab does,
and composes it next to the live video, so one `vlc rtsp://...` link shows both.

Environment:
    SOURCE_URL  RTSP stream with the detection video (H.264)
    TARGET_URL  RTSP path to publish the combined stream on
    AD_URL      web UI ad endpoint
    PANEL_WIDTH, PANEL_HEIGHT  size of each half of the output (the ad is scaled to fit it)
"""

import logging
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

SOURCE_URL = os.getenv("SOURCE_URL", "rtsp://mediamtx:8554/samplestream-h264")
TARGET_URL = os.getenv("TARGET_URL", "rtsp://mediamtx:8554/samplestream-ads")
AD_URL = os.getenv("AD_URL", "http://web-ui:5000/get_current_advertisement")
PANEL_WIDTH = int(os.getenv("PANEL_WIDTH", "960"))
PANEL_HEIGHT = int(os.getenv("PANEL_HEIGHT", "1080"))
AD_FILE = os.path.join(os.getenv("AD_DIR", "/tmp"), "current_ad.jpg")
POLL_SECONDS = 1.0
CLIENT_ID = f"rtsp-stream-{time.time_ns()}"  # fresh per process: the web UI tracks which clients got the current ad

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("rtsp-ads")

# The web UI is on the compose network; a corporate proxy must not be used to reach it.
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def write_placeholder():
    """Shown until the first ad has been generated (the first one takes a while to load the model)."""
    size = f"{PANEL_WIDTH}x{PANEL_HEIGHT}"
    text = "drawtext=text='Waiting for an ad...':fontcolor=white:fontsize=48:x=(w-text_w)/2:y=(h-text_h)/2"
    for vf in (text, "null"):
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=0x202020:s={size}",
               "-vf", vf, "-frames:v", "1", "-y", AD_FILE + ".tmp.jpg"]
        if subprocess.run(cmd, check=False).returncode == 0:
            os.replace(AD_FILE + ".tmp.jpg", AD_FILE)
            return
    raise RuntimeError("could not create the placeholder image")


def poll_ads():
    """Save each new ad; the web UI returns an ad once per client and 204 while nothing changed."""
    # No width/height: the web UI would remember them as the display size and change the ads that
    # browser clients get. Ads are generated at the usual size and scaled into the panel here.
    query = urllib.parse.urlencode({"client_id": CLIENT_ID})
    while True:
        try:
            with OPENER.open(f"{AD_URL}?{query}", timeout=10) as response:
                kind = response.headers.get_content_type()
                body = response.read()
                if response.status == 200 and kind == "image/jpeg" and body:
                    tmp = AD_FILE + ".tmp.jpg"
                    with open(tmp, "wb") as handle:
                        handle.write(body)
                    os.replace(tmp, AD_FILE)  # replaced atomically so ffmpeg never reads half a file
                    log.info("New ad received (%d bytes).", len(body))
                elif response.status == 200:
                    log.info("Skipping a %s ad: only image ads can be shown in the stream.", kind)
        except (urllib.error.URLError, OSError) as error:
            log.warning("Ad endpoint not reachable yet: %s", error)
        time.sleep(POLL_SECONDS)


def compose_command():
    half = f"{PANEL_WIDTH}:{PANEL_HEIGHT}"
    pad = "pad={}:(ow-iw)/2:(oh-ih)/2:black".format(half)
    graph = (
        f"[0:v]scale={half}:force_original_aspect_ratio=decrease,{pad}[video];"
        f"[1:v]scale={half}:force_original_aspect_ratio=decrease,{pad}[ad];"
        "[video][ad]hstack=inputs=2,fps=25,format=yuv420p"
    )
    return [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-rtsp_transport", "tcp", "-i", SOURCE_URL,
        "-re", "-f", "image2", "-loop", "1", "-framerate", "2", "-i", AD_FILE,  # re-read, so a new ad shows up
        "-filter_complex", graph, "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency", "-g", "50",
        "-f", "rtsp", "-rtsp_transport", "tcp", TARGET_URL,
    ]


def main():
    write_placeholder()
    threading.Thread(target=poll_ads, daemon=True).start()
    while True:
        log.info("Publishing %s", TARGET_URL)
        subprocess.run(compose_command(), check=False)
        time.sleep(2)  # the source is not up yet, or mediamtx restarted


if __name__ == "__main__":
    sys.exit(main())
