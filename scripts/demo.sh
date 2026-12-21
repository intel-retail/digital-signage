#!/usr/bin/env bash
#
# Apache v2 license
# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0
#
# Backs `make demo`: runs the digital signage stack on the sample video (CAMERA unset), a USB
# camera (CAMERA=usb or CAMERA=/dev/videoN) or an IP camera (CAMERA=rtsp://...). Stop it with
# `make down`.
#
# Resolution and validation of CAMERA happen first, so a missing or ambiguous camera stops the
# command before anything is started.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

CAMERA="${CAMERA:-}"
HEADLESS="${HEADLESS:-}"
WAIT_SECONDS="${DEMO_WAIT_SECONDS:-180}"
RTSP_PORT=8554
RTSP_PATH=samplestream

# Digital Signage has one use case, so `make demo` runs it; any other word is unknown.
if [[ $# -gt 0 ]]; then
    echo "Unknown use case \"$1\"."
    echo "Pick a use case:"
    echo "  make demo   Digital signage: product detection and ad display"
    echo "Add CAMERA=usb to use your USB camera."
    exit 1
fi

# The address other machines on the network reach this box at.
box_address() {
    local ip="${HOST_IP:-}"
    if [[ -z "$ip" || "$ip" == 127.* ]]; then
        ip="$(ip route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -n1)"
    fi
    echo "${ip:-$(hostname -I 2>/dev/null | cut -d' ' -f1)}"
}

headless=false
if [[ -n "$HEADLESS" && "$HEADLESS" != 0 ]] || [[ -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then
    headless=true
fi

if $headless; then
    address="$(box_address)"
    export RTSP_BIND_IP="$address"
    export COMPOSE_PROFILES=headless
    RTSP_PATH=samplestream-ads
fi

# Check the camera first so a bad CAMERA is reported before any setup checks.
python3 scripts/camera.py --example-cmd "make demo" resolve "$CAMERA" >/dev/null

"${MAKE:-make}" up CAMERA="$CAMERA"

# Published ports bind to HOST_IP (loopback by default); `make` exports it from .env.
url="https://${HOST_IP:-127.0.0.1}:5000"

echo "Waiting for the demo to come up (up to ${WAIT_SECONDS}s)..."
ready=false
for ((i = 0; i < WAIT_SECONDS; i += 3)); do
    if curl --noproxy '*' -ksf -o /dev/null "$url"; then ready=true; break; fi
    sleep 3
done
$ready || echo "The demo is still starting. Check progress with: make status"

# The web UI answers before the pipeline has loaded its model and received its first frame, so the
# video would show "stream not available". Wait for the stream to go online before saying it is ready.
pipeline_streaming() {
    # The stream is up once mediamtx reports the path online (a few seconds after frames start).
    docker logs mediamtx 2>&1 | grep -q "\[path ${RTSP_PATH}\] stream is available"
}
echo "Waiting for the video stream (loading the detection model can take a minute)..."
streaming=false
for ((i = 0; i < WAIT_SECONDS; i += 3)); do
    if pipeline_streaming; then streaming=true; break; fi
    sleep 3
done
if ! $streaming; then
    echo "No video frames yet. For a camera, check it is not in use by another program and that it streams;"
    echo "see: make status and docker logs dlstreamer-pipeline-server"
fi

# The image model and ASe load and warm up in the background after start; opening the demo only once
# they are ready means the first ad is not delayed by loading.
aig_ready() {
    docker logs aig-server 2>&1 | grep -qE "Image pipeline ready|warm-up (failed|is skipped)|warm-up skipped"
}
echo "Warming up ad generation (loading the image model can take a while)..."
for ((i = 0; i < WAIT_SECONDS; i += 3)); do
    if aig_ready; then break; fi
    sleep 3
done

echo
if $headless; then
    echo "Headless demo running. From another machine on the same network, run:"
    echo "  vlc rtsp://${address}:${RTSP_PORT}/${RTSP_PATH}"
    echo "It shows the detection video (left) and the generated ad (right); ads appear shortly after an object is seen."
    echo "Detection video only: vlc rtsp://${address}:${RTSP_PORT}/samplestream-h264"
elif command -v xdg-open >/dev/null 2>&1; then
    echo "Opening the demo in your browser: $url"
    xdg-open "$url" >/dev/null 2>&1 &
else
    echo "Open this link in a browser to see the demo: $url"
fi
echo "Stop the demo with: make down"
