#!/usr/bin/env python3
#
# Apache v2 license
# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0
#
"""Write a pipeline-server config that reads a live camera instead of the sample video.

    demo_pipeline.py usb  /dev/usb-camera  OUT.json [/dev/videoN]  # container path, optional host path
    demo_pipeline.py rtsp rtsp://host/...  OUT.json

The source of the base config (configs/pid/config.json) is replaced up to its detection stage;
detection, watermark, device and destinations are kept exactly as configured.
"""

import json
import os
import sys

BASE_CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "configs", "pid", "config.json")
TAIL_START = "gvadetect"
DECODE = "videoconvert ! video/x-raw,format=BGR ! "


def usb_source(container_path, host_path):
    """Raw cameras go straight to videoconvert; MJPEG-only cameras need jpegdec, H.264/HEVC-only ones decodebin."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import camera

    try:
        formats = set(camera.probe(host_path)[2])
    except OSError:
        formats = set()
    raw = formats - {"MJPG", "JPEG", "H264", "HEVC"}
    if formats and not raw and formats & {"MJPG", "JPEG"}:
        return f"v4l2src device={container_path} ! image/jpeg ! jpegdec ! "
    if formats and not raw:
        return f"v4l2src device={container_path} ! decodebin ! "
    return f"v4l2src device={container_path} ! "


def build_source(kind, value, host_path=""):
    if kind == "usb":
        return usb_source(value, host_path)
    if kind == "rtsp":
        return (
            f'rtspsrc location="{value}" latency=0 drop-on-latency=true ! rtph264depay ! '
            "video/x-h264,stream-format=byte-stream ! decodebin3 ! "
        )
    raise ValueError(f"unknown camera kind: {kind}")


def main(argv):
    if len(argv) not in (4, 5):
        print(__doc__, file=sys.stderr)
        return 2
    kind, value, out = argv[1:4]
    host_path = argv[4] if len(argv) == 5 else value
    with open(BASE_CONFIG, encoding="utf-8") as handle:
        config = json.load(handle)
    for pipeline in config["config"]["pipelines"]:
        tail = pipeline["pipeline"]
        if TAIL_START not in tail:
            print(f"Pipeline {pipeline['name']} has no {TAIL_START} element to attach the camera to.", file=sys.stderr)
            return 1
        pipeline["pipeline"] = build_source(kind, value, host_path) + DECODE + tail[tail.index(TAIL_START):]
    out_dir = os.path.dirname(os.path.abspath(out))
    os.makedirs(out_dir, mode=0o700, exist_ok=True)
    os.chmod(out_dir, 0o700)  # the config can hold RTSP credentials, also in an existing directory
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(config, handle, indent=4)
        handle.write("\n")
    os.chmod(out, 0o644)  # the container user must read it; it holds RTSP credentials, so keep it out of git
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
