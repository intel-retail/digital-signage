#
# Apache v2 license
# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0
#

import importlib.util
import logging
import os
from uuid import uuid4

import pytest

from utils.common_utils import APP_ROOT, assert_condition, exec_command


pytestmark = pytest.mark.configuration
logger = logging.getLogger(__name__)


def test_host_ip(tmp_path):
    logger.info("TC_CFG_001: Checking valid and invalid HOST_IP values")
    cases = [
        ("127.0.0.1", True),
        ("192.168.1.10", True),
        ("", False),
        ("localhost", False),
        ("256.1.1.1", False),
        ("192.168.1", False),
        ("::1", False),
    ]
    env_file = tmp_path / ".env"
    for host_ip, valid in cases:
        logger.info("TC_CFG_001: Checking HOST_IP case %r (expected valid=%s)", host_ip, valid)
        env_file.write_text(f"HOST_IP={host_ip}\n", encoding="utf-8")
        result = exec_command(
            ["make", "--no-print-directory", f"ENV_FILE={env_file}", "validate_host_ip"],
            capture_output=True,
        )
        logger.info("TC_CFG_001: HOST_IP validation exit code=%s; expected valid=%s", result.returncode, valid)
        assert_condition(
            (result.returncode == 0) == valid,
            f"HOST_IP={host_ip!r}:\n{result.stdout}{result.stderr}",
        )


def test_webrtc_credentials(tmp_path):
    logger.info("TC_CFG_002: Checking WebRTC username and password validation cases")
    cases = [
        ("Signage", "valid", True),
        ("", "valid", False),
        ("Abcd", "valid", False),
        ("User123", "valid", False),
        ("Signage", "blank", False),
        ("Signage", "short", False),
        ("Signage", "letters_only", False),
        ("Signage", "digits_only", False),
        ("Signage", "special", False),
    ]
    generated = uuid4().hex + "A1"
    passwords = {
        "valid": generated,
        "blank": "",
        "short": generated[:3],
        "letters_only": "A" * 12,
        "digits_only": "1" * 12,
        "special": generated + "!",
    }
    env_file = tmp_path / ".env"
    for username, password_case, valid in cases:
        logger.info("TC_CFG_002: Checking username %r with password case %s (expected valid=%s)", username, password_case, valid)
        env_file.write_text(
            f"MTX_WEBRTCICESERVERS2_0_USERNAME={username}\n"
            f"MTX_WEBRTCICESERVERS2_0_PASSWORD={passwords[password_case]}\n",
            encoding="utf-8",
        )
        result = exec_command(
            ["make", "--no-print-directory", f"ENV_FILE={env_file}", "check_env_variables"],
            capture_output=True,
        )
        logger.info(
            "TC_CFG_002: Credential validation username=%r password_case=%s exit code=%s; expected valid=%s",
            username, password_case, result.returncode, valid,
        )
        assert_condition(
            (result.returncode == 0) == valid,
            f"Username={username!r}, password case={password_case}:\n{result.stdout}{result.stderr}",
        )


BENCHMARK_TARGETS = [
    "benchmark-pid", "benchmark-aig", "benchmark-web-ui", "benchmark-qdrant",
    "benchmark-metrics", "benchmark-e2e", "benchmark-all", "consolidate-benchmarks",
]


@pytest.mark.parametrize("target", BENCHMARK_TARGETS)
def test_benchmark_refuses_camera(target):
    logger.info("TC_CFG_003: %s must refuse CAMERA without starting anything", target)
    result = exec_command(["make", "--no-print-directory", target, "CAMERA=usb"], capture_output=True)
    assert_condition(result.returncode != 0, f"{target} accepted CAMERA:\n{result.stdout}{result.stderr}")
    assert_condition(
        "Benchmarks run on the sample video so results can be compared across machines." in result.stdout
        and "  make demo CAMERA=usb" in result.stdout,
        f"{target} did not print the refusal message:\n{result.stdout}{result.stderr}",
    )


def test_benchmark_refuses_camera_from_environment():
    logger.info("TC_CFG_003: CAMERA exported in the environment must be refused although .env sets CAMERA=")
    result = exec_command(["make", "--no-print-directory", "benchmark-pid"], capture_output=True,
                          env={**os.environ, "CAMERA": "usb"})
    assert_condition(
        result.returncode != 0 and "CAMERA is for demos." in result.stdout,
        f"benchmark-pid accepted CAMERA from the environment:\n{result.stdout}{result.stderr}",
    )


def test_demo_camera_messages(tmp_path):
    logger.info("TC_CFG_004: make demo must reject an unusable CAMERA before starting anything")
    env = {**os.environ, "PWD": str(APP_ROOT), "CAMERA_SYSFS_DIR": str(tmp_path)}
    cases = [
        ("usb", "No USB camera found. Check that it's plugged in, then run ls /dev/video* to confirm it shows up."),
        ("/dev/video999", "Camera /dev/video999 not found."),
        ("webcam", "CAMERA must be usb, a device path such as /dev/video2"),
        ("rtsp://camera:abc/live", "CAMERA must be usb, a device path such as /dev/video2"),
        ("rtsp://[bad/live", "CAMERA must be usb, a device path such as /dev/video2"),
    ]
    for camera, message in cases:
        result = exec_command(
            ["make", "--no-print-directory", "demo", f"CAMERA={camera}"], capture_output=True, env=env,
        )
        assert_condition(result.returncode != 0, f"CAMERA={camera} was accepted")
        assert_condition(message in result.stderr, f"CAMERA={camera}:\n{result.stdout}{result.stderr}")
        assert_condition("Starting" not in result.stdout, f"CAMERA={camera} started the demo")


def _load_camera_module():
    spec = importlib.util.spec_from_file_location("camera", APP_ROOT / "scripts" / "camera.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_usb_camera_selection(tmp_path, monkeypatch):
    logger.info("TC_CFG_005: CAMERA=usb counts one camera per USB device and only colour streams")
    camera = _load_camera_module()
    usb_devices = {"webcam": "Logitech C920", "realsense": "Intel RealSense D435"}
    nodes = {  # video index -> (usb device, V4L2 card, capture capable, pixel formats)
        0: ("webcam", "C920", True, ["YUYV", "MJPG"]),
        1: ("webcam", "C920", False, []),  # metadata node
        2: ("realsense", "Depth", True, ["Z16 "]),
        3: ("realsense", "Infrared", True, ["GREY", "UYVY"]),  # UYVY alone would look like colour
        4: ("realsense", "Metadata", False, []),
        5: ("realsense", "RGB", True, ["YUYV", "MJPG"]),
    }
    sysfs, dev = tmp_path / "sys", tmp_path / "dev"
    dev.mkdir()
    for index, (usb, _, _, _) in nodes.items():
        usb_dir = tmp_path / "usb" / usb
        interface = usb_dir / "1-1:1.0"
        interface.mkdir(parents=True, exist_ok=True)
        (usb_dir / "idVendor").write_text("0000")
        (usb_dir / "product").write_text(usb_devices[usb])
        (sysfs / f"video{index}").mkdir(parents=True)
        (sysfs / f"video{index}" / "device").symlink_to(interface)
        (dev / f"video{index}").write_text("")
    monkeypatch.setattr(camera, "SYSFS_DIR", str(sysfs))
    monkeypatch.setattr(camera, "DEV_DIR", str(dev))
    monkeypatch.setattr(
        camera, "probe", lambda path: nodes[int(path.rsplit("video", 1)[1])][1:],
    )

    with pytest.raises(camera.CameraError) as several:
        camera.resolve("usb", "make demo")
    listing = str(several.value)
    assert_condition(
        "/dev/video0 " in listing and "/dev/video5 " in listing and "Logitech C920" in listing
        and "/dev/video2 " not in listing and "/dev/video3 " not in listing,
        f"Unexpected listing:\n{listing}",
    )

    for index in (0, 1):  # only the multi-node camera attached: it counts once, on its colour stream
        del nodes[index]
        (dev / f"video{index}").unlink()
    assert_condition(
        camera.resolve("usb", "make demo")[:2] == ("usb", str(dev / "video5")),
        "A multi-node camera must resolve to its colour stream",
    )


def test_demo_unknown_use_case():
    logger.info("TC_CFG_006: make demo foo names the unknown use case, lists the real one, starts nothing")
    result = exec_command(["make", "--no-print-directory", "demo", "foo"], capture_output=True)
    assert_condition(result.returncode != 0, "make demo foo was accepted")
    assert_condition(
        'Unknown use case "foo".' in result.stdout
        and "Pick a use case:" in result.stdout
        and "Add CAMERA=usb to use your USB camera." in result.stdout
        and "Starting" not in result.stdout,
        f"Unexpected output:\n{result.stdout}{result.stderr}",
    )