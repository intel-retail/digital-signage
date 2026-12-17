#
# Apache v2 license
# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by `make up` (POSIX sh): turns the CAMERA setting into the variables docker-compose.yml
# reads. CAMERA is empty (the sample video), usb, /dev/videoN or rtsp://...
#
#   CAMERA=usb . ./scripts/camera_setup.sh
#
# For a camera it writes .demo/pid-config.json (the normal pipeline with only the video source
# swapped) and exports PID_CONFIG_FILE, USB_CAMERA_DEVICE, USB_CAMERA_GID or RTSP_CAMERA_IP.
# Without a camera it changes nothing.

CAMERA_CONTAINER_DEVICE=/dev/usb-camera
CAMERA_DEMO_DIR=.demo

camera_resolved=$(python3 scripts/camera.py --example-cmd "make demo" resolve "${CAMERA:-}") || return 1
camera_kind=$(printf '%s' "$camera_resolved" | cut -f1)
camera_value=$(printf '%s' "$camera_resolved" | cut -f2)
camera_name=$(printf '%s' "$camera_resolved" | cut -f3)

case "$camera_kind" in
    usb)
        echo "Using USB camera $camera_name ($camera_value)."
        python3 scripts/demo_pipeline.py usb "$CAMERA_CONTAINER_DEVICE" "$CAMERA_DEMO_DIR/pid-config.json" "$camera_value" || return 1
        export PID_CONFIG_FILE="$CAMERA_DEMO_DIR/pid-config.json"
        export USB_CAMERA_DEVICE="$camera_value"
        USB_CAMERA_GID=$(stat -c '%g' "$camera_value")
        export USB_CAMERA_GID
        export AD_ALLOW_UNKNOWN_PRODUCTS=true # a live camera can show any object, not only catalogue items
        ;;
    rtsp)
        echo "Using IP camera $camera_name."
        python3 scripts/demo_pipeline.py rtsp "$camera_value" "$CAMERA_DEMO_DIR/pid-config.json" || return 1
        export PID_CONFIG_FILE="$CAMERA_DEMO_DIR/pid-config.json"
        export RTSP_CAMERA_IP="${camera_name%:*}" # added to no_proxy for the pipeline server
        export AD_ALLOW_UNKNOWN_PRODUCTS=true
        ;;
    *)
        echo "Using the sample video."
        ;;
esac
