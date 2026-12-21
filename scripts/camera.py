#!/usr/bin/env python3
#
# Apache v2 license
# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0
#
"""Resolve the CAMERA setting of `make demo` to a concrete video source.

Shared by every camera-dependent use-case repo: the file has no repo-specific logic and uses only
the Python standard library, so it can be copied as is (or consumed from performance-tools).

    camera.py [--example-cmd "make demo asc"] resolve [CAMERA]

CAMERA values:
    (empty)        the repo's default sample video
    usb            the one USB camera found
    /dev/videoN    that specific camera
    rtsp://...     an IP camera

On success one tab-separated line is printed on stdout: ``<kind>\\t<value>\\t<name>`` where kind is
``default``, ``usb`` or ``rtsp``. On failure a message is printed on stderr and the exit code is 1,
so callers can stop before starting anything.
"""

import argparse
import errno
import fcntl
import os
import re
import socket
import struct
import sys
from urllib.parse import urlsplit

DEV_DIR = os.environ.get("CAMERA_DEV_DIR", "/dev")
SYSFS_DIR = os.environ.get("CAMERA_SYSFS_DIR", "/sys/class/video4linux")

NO_USB_CAMERA = (
    "No USB camera found. Check that it's plugged in, "
    "then run ls /dev/video* to confirm it shows up."
)
INVALID_CAMERA = (
    "CAMERA must be usb, a device path such as /dev/video2, or an IP camera such as "
    "rtsp://<host>:<port>/<stream>."
)

V4L2_CAP_VIDEO_CAPTURE = 0x00000001
V4L2_CAP_VIDEO_CAPTURE_MPLANE = 0x00001000
V4L2_CAP_DEVICE_CAPS = 0x80000000
V4L2_BUF_TYPE_VIDEO_CAPTURE = 1
V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE = 9


def _ioc(direction, nr, size):
    return (direction << 30) | (size << 16) | (ord("V") << 8) | nr


VIDIOC_QUERYCAP = _ioc(2, 0, 104)  # _IOR('V', 0, struct v4l2_capability)
VIDIOC_ENUM_FMT = _ioc(3, 2, 64)  # _IOWR('V', 2, struct v4l2_fmtdesc)

# Pixel formats that carry a colour picture. Depth, infrared, greyscale and metadata nodes of
# multi-stream cameras (for example Intel RealSense) only expose formats outside this set.
COLOUR_FORMATS = {
    "MJPG", "JPEG", "YUYV", "YVYU", "VYUY", "UYVY", "NV12", "NV21", "YU12", "YV12", "422P",
    "RGB3", "BGR3", "RGB4", "BGR4", "RGBP", "H264", "HEVC",
}
# Greyscale and depth formats mark infrared and depth nodes, even when they also list a colour
# format such as UYVY.
MONO_FORMATS = {"GREY", "Y8  ", "Y10 ", "Y12 ", "Y16 ", "Y8I ", "Y12I", "Z16 "}
# Formats a plain colour webcam offers; used to prefer the colour node when a camera has several
# candidates (UYVY alone is also used by some infrared streams).
PREFERRED_FORMATS = {"MJPG", "JPEG", "YUYV", "NV12", "H264", "RGB3", "BGR3"}


class CameraError(Exception):
    """A user-facing problem with the CAMERA value or the attached cameras."""


class Node:
    """One /dev/videoN device node."""

    def __init__(self, path, group, name, capture, formats):
        self.path = path
        self.group = group
        self.name = name
        self.capture = capture
        self.formats = formats

    @property
    def index(self):
        return int(re.search(r"(\d+)$", self.path).group(1))

    @property
    def colour(self):
        formats = set(self.formats)
        return self.capture and bool(COLOUR_FORMATS & formats) and not MONO_FORMATS & formats

    @property
    def rank(self):
        return (0 if PREFERRED_FORMATS & set(self.formats) else 1, self.index)


def _fourcc(value):
    return struct.pack("<I", value).decode("ascii", "replace")


def probe(path):
    """Return (card name, can capture video, pixel formats) of a V4L2 node."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    try:
        buf = bytearray(104)
        fcntl.ioctl(fd, VIDIOC_QUERYCAP, buf)
        card = bytes(buf[16:48]).split(b"\0", 1)[0].decode("utf-8", "replace")
        capabilities, device_caps = struct.unpack_from("<II", buf, 84)
        caps = device_caps if capabilities & V4L2_CAP_DEVICE_CAPS else capabilities
        if caps & V4L2_CAP_VIDEO_CAPTURE:
            buf_type = V4L2_BUF_TYPE_VIDEO_CAPTURE
        elif caps & V4L2_CAP_VIDEO_CAPTURE_MPLANE:
            buf_type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE
        else:
            return card, False, []
        formats = []
        for index in range(64):
            desc = bytearray(64)
            struct.pack_into("<II", desc, 0, index, buf_type)
            try:
                fcntl.ioctl(fd, VIDIOC_ENUM_FMT, desc)
            except OSError as exc:
                if exc.errno == errno.EINVAL:
                    break
                raise
            formats.append(_fourcc(struct.unpack_from("<I", desc, 44)[0]))
        return card, True, formats
    finally:
        os.close(fd)


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read().strip()
    except OSError:
        return ""


def _usb_device_dir(video_name):
    """Return the sysfs directory of the USB device behind videoN, or None if it is not USB."""
    link = os.path.join(SYSFS_DIR, video_name, "device")
    if not os.path.exists(link):
        return None
    path = os.path.realpath(link)
    while path not in ("/", ""):
        if os.path.exists(os.path.join(path, "idVendor")):
            return path
        path = os.path.dirname(path)
    return None


def discover():
    """Return (usb nodes, paths that could not be opened) for every /dev/videoN."""
    nodes, denied = [], []
    if not os.path.isdir(SYSFS_DIR):
        return nodes, denied
    names = [n for n in os.listdir(SYSFS_DIR) if re.fullmatch(r"video\d+", n)]
    for video in sorted(names, key=lambda n: int(n[5:])):
        usb_dir = _usb_device_dir(video)
        path = os.path.join(DEV_DIR, video)
        if usb_dir is None or not os.path.exists(path):
            continue
        try:
            card, capture, formats = probe(path)
        except PermissionError:
            denied.append(path)
            continue
        except OSError:
            continue
        # The USB product string is the name on the box; the V4L2 card name is cut at 31 chars.
        name = _read(os.path.join(usb_dir, "product")) or card or video
        nodes.append(Node(path, usb_dir, name, capture, formats))
    return nodes, denied


def colour_cameras(nodes):
    """One entry per physical camera that streams colour: its best colour node."""
    groups = {}
    for node in nodes:
        if node.colour:
            groups.setdefault(node.group, []).append(node)
    best = [min(group, key=lambda n: n.rank) for group in groups.values()]
    return sorted(best, key=lambda n: n.index)


def holder(path):
    """Return "name (PID n)" of a process of this user that has the device open, if any."""
    target = os.path.realpath(path)
    for proc in os.listdir("/proc"):
        if not proc.isdigit() or int(proc) == os.getpid():
            continue
        try:
            for fd in os.listdir(f"/proc/{proc}/fd"):
                if os.path.realpath(f"/proc/{proc}/fd/{fd}") == target:
                    return f"{_read(f'/proc/{proc}/comm') or 'another program'} (PID {proc})"
        except OSError:
            continue
    return None


def _busy_message(path, who):
    message = f"{path} is in use by {who}. Close it, then run the command again."
    if who.startswith(("pipewire", "wireplumber")):
        message += " The desktop session holds this camera; systemctl --user stop wireplumber releases it."
    return message


def _permission_message(paths):
    return (
        f"Cannot open {paths[0]}: permission denied. Add your user to the video group with "
        "sudo usermod -aG video $USER, then log out and back in."
    )


def _listing(cameras, example_cmd):
    lines = ["Several cameras found. Pick one:"]
    width = max(len(f"CAMERA={c.path}") for c in cameras)
    for cam in cameras:
        lines.append(f"  {f'CAMERA={cam.path}'.ljust(width)}   {cam.name}")
    lines.append(f"Example: {example_cmd} CAMERA={cameras[0].path}")
    return "\n".join(lines)


def resolve_usb(example_cmd):
    nodes, denied = discover()
    cameras = colour_cameras(nodes)
    if not cameras:
        raise CameraError(_permission_message(denied) if denied else NO_USB_CAMERA)
    if len(cameras) > 1:
        raise CameraError(_listing(cameras, example_cmd))
    who = holder(cameras[0].path)
    if who:
        raise CameraError(_busy_message(cameras[0].path, who))
    return "usb", cameras[0].path, cameras[0].name


def resolve_device(path, example_cmd):
    if not re.fullmatch(r"/dev/video\d+", path):
        raise CameraError(INVALID_CAMERA)
    if not os.path.exists(path):
        raise CameraError(
            f"Camera {path} not found. Run ls /dev/video* to see which cameras are available."
        )
    try:
        card, capture, formats = probe(path)
    except PermissionError:
        raise CameraError(_permission_message([path])) from None
    except OSError:
        raise CameraError(f"{path} is not a camera. Run ls /dev/video* to see which are.") from None
    node = Node(path, path, card or path, capture, formats)
    if not node.colour:
        message = f"{path} does not deliver a colour video stream (it is a depth, infrared or metadata node)."
        cameras = colour_cameras(discover()[0])
        if cameras:
            message += "\n" + _listing(cameras, example_cmd)
        raise CameraError(message)
    who = holder(path)
    if who:
        raise CameraError(_busy_message(path, who))
    video = os.path.basename(path)
    usb_dir = _usb_device_dir(video)
    name = (_read(os.path.join(usb_dir, "product")) if usb_dir else "") or card or path
    return "usb", path, name


def resolve_rtsp(url):
    try:
        parts = urlsplit(url)
        port = parts.port or 554
    except ValueError:
        raise CameraError(INVALID_CAMERA) from None
    if not parts.hostname or re.search(r"[\s\"']", url):
        raise CameraError(INVALID_CAMERA)
    try:
        socket.create_connection((parts.hostname, port), timeout=3).close()
    except OSError:
        # Never echo the URL back: it usually carries the camera password.
        raise CameraError(
            f"Cannot reach the IP camera at {parts.hostname}:{port}. "
            "Check the address and that the camera is on the same network."
        ) from None
    return "rtsp", url, f"{parts.hostname}:{port}"


def resolve(camera, example_cmd):
    camera = (camera or "").strip()
    if not camera:
        return "default", "", ""
    if camera.lower() == "usb":
        return resolve_usb(example_cmd)
    if camera.startswith("/dev/"):
        return resolve_device(camera, example_cmd)
    if camera.lower().startswith("rtsp://"):
        return resolve_rtsp(camera)
    raise CameraError(INVALID_CAMERA)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--example-cmd", default="make demo", help="command shown in the 'Pick one' example")
    sub = parser.add_subparsers(dest="action", required=True)
    resolve_parser = sub.add_parser("resolve", help="validate CAMERA and print the resolved source")
    resolve_parser.add_argument("camera", nargs="?", default="")
    args = parser.parse_args(argv)
    try:
        print("\t".join(resolve(args.camera, args.example_cmd)))
    except CameraError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
