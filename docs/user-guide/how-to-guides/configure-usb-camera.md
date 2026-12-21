# Use a USB or IP Camera for a Demo

Run the application on a live camera instead of the sample video with one command. The
`CAMERA` setting of `make demo` accepts a USB camera, a specific USB camera, or an IP camera.

## Prerequisites

- The application is set up as described in [Get Started](../get-started.md): `.env` is filled in
  and `make download_models` and `make build` have finished (both are one-time steps; how long they
  take depends on your network and machine).
- For a USB camera, a Linux host with the camera plugged in. Confirm that it shows up:

  ```bash
  ls /dev/video*
  ```

- Your user can open the camera. If a command reports `permission denied`, run
  `sudo usermod -aG video $USER`, then log out and back in.

## Run the Demo

| Command | What happens |
|---|---|
| `make demo` | The default sample video |
| `make demo CAMERA=usb` | The one USB camera found |
| `make demo CAMERA=/dev/video2` | That camera, for when several are plugged in |
| `make demo CAMERA=rtsp://<user>:<password>@<host>:<port>/<stream>` | An IP camera |

The demo validates `CAMERA` before it starts anything, then starts all services.

- **With a screen**, it opens the web UI in a browser window.
- **Without a screen**, or with `HEADLESS=1` (which forces this mode even when `DISPLAY` is set), it
  prints a link to open from another machine on the same network, using the box's network address:

  ```text
  vlc rtsp://10.0.0.5:8554/samplestream-ads
  ```

  This stream shows the detection video (left) and the current generated ad (right), so the ads
  are visible without a browser. Until the first ad is generated the right half reads "Waiting for an ad...". Paste only the `rtsp://...` address
  into VLC (Media > Open Network Stream). The detection video alone is on
  `rtsp://10.0.0.5:8554/samplestream-h264`.

  The pipeline's WebRTC stream is VP9, which VLC cannot play, so headless mode also starts two
  small services (compose profile `headless`): `rtsp-h264` re-encodes it to H.264, and `rtsp-ads`
  (`scripts/rtsp_ads.py`) asks the web UI for the current ad the way a browser tab does and
  composes it next to the video. Only image ads are shown; a video ad (LTX-Video) is skipped. Both
  services use the CPU and are removed by `make down`. They exist only in headless mode, so the
  browser flow and the ad pipeline are unchanged.

  The RTSP port (8554) is published on the box's network address only in this mode. Otherwise it
  stays on loopback. Other machines can watch the streams but cannot publish to them: only the
  containers and this host can. RTSP is served over TCP only. The web UI is also available at `https://<HOST_IP>:5000`.

`make demo foo` (any word after `demo`) prints `Unknown use case "foo".` with the list of use
cases and starts nothing. Stop the demo with:

```bash
make down
```

`make down` leaves the next `make up` on the sample video, exactly as before.

## Set the Camera in `.env`

Like the sample video, the camera is one line in `.env`. Edit it and run `make up` (or `make demo`):

```text
CAMERA=            # empty: the sample video
CAMERA=usb         # the one USB camera found
CAMERA=/dev/video2 # a specific USB camera
CAMERA=rtsp://<user>:<password>@<host>:<port>/<stream>   # an IP camera
```

`CAMERA=usb make up` is not needed: `make up` reads the same setting, checks the camera first, and
prints `Using USB camera <name> (<device>).` or `Using the sample video.` A value on the command
line, such as `make demo CAMERA=usb`, overrides `.env`. Benchmarks ignore the `.env` value and
always use the sample video. Set it back to empty to return to the sample video.

## Why No Ad Appears on a Camera

Ads are generated only for products listed in `web-ui/ProductAssociations.csv` (for example apple,
banana, bottle, cup, laptop, cell phone, book, pizza). Other detections, such as `person` or
`chair`, are drawn on the video but trigger no ad, and the UI shows no ad (`current ad` returns
HTTP 204). Hold one of the listed items in front of the camera to see an ad.

## Messages

| Situation | What you see |
|---|---|
| `CAMERA=usb`, no USB camera attached | `No USB camera found. Check that it's plugged in, then run ls /dev/video* to confirm it shows up.` |
| `CAMERA=usb`, several cameras attached | A list of the cameras that deliver a colour video stream, with the command to run next |
| `CAMERA=/dev/videoN` that does not exist | `Camera /dev/videoN not found. Run ls /dev/video* to see which cameras are available.` |
| `CAMERA=rtsp://...` that cannot be reached | `Cannot reach the IP camera at <host>:<port>. Check the address and that the camera is on the same network.` |
| The camera is already open in another program | `/dev/videoN is in use by <program> (PID n). Close it, then run the command again.` A desktop session (`pipewire`/`wireplumber`) can hold a camera; `systemctl --user stop wireplumber` releases it. |
| Any other value | `CAMERA must be usb, a device path such as /dev/video2, or an IP camera such as rtsp://<host>:<port>/<stream>.` |

When several cameras are attached, the list looks like this. Pick one and add it to the command:

```text
Several cameras found. Pick one:
  CAMERA=/dev/video0   Logitech C920
  CAMERA=/dev/video6   Intel RealSense D435
Example: make demo CAMERA=/dev/video0
```

A camera that exposes several device nodes (colour, depth, infrared, metadata) counts as one
camera, and `CAMERA=usb` runs on its colour stream. Depth, infrared and metadata nodes are never
listed. Pointing `CAMERA` at one of them is refused.

## How It Works

`make demo` generates a pipeline config in `.demo/` (git-ignored) from `configs/pid/config.json`
and swaps only the video source: `v4l2src` (with `jpegdec` for MJPEG-only cameras) for a USB camera, `rtspsrc` for an IP camera. The
detection model, device and outputs stay as configured. For a USB camera it also hands that one
device to the `dlstreamer-pipeline-server` container through the optional `PID_CONFIG_FILE`,
`USB_CAMERA_DEVICE` and `USB_CAMERA_GID` variables in `docker-compose.yml`. Without `CAMERA` they
fall back to the normal config and no camera. `configs/pid/config.json` is not modified.

## How Long It Takes

- **First time:** `make download_models` and `make build` are one-time steps and take the longest.
- **`make demo`:** once models and images exist it waits for the video stream and for the image model
  to load and warm up, so the web UI and the first ad are ready when it returns. If either does not
  finish within the wait limit (`DEMO_WAIT_SECONDS`), the demo still starts and the first ad is slower.
- **Video in the browser:** it can take a moment after the page opens, because the browser first
  sets up the WebRTC connection. Ads are generated meanwhile, so one can appear before the video does.
- **Headless:** the stream link works as soon as `make demo` returns; until the first ad is ready the
  right half shows "Waiting for an ad...".

## Ads for Any Object

On a live camera (`CAMERA` set), `make demo` sets `AD_ALLOW_UNKNOWN_PRODUCTS=true`, so any object the
model detects gets an ad built from its label, even if it has no row in
`web-ui/ProductAssociations.csv`. Catalogue items still use their configured cross-sell ads. The
sample video keeps the default (`false`); set `AD_ALLOW_UNKNOWN_PRODUCTS=true` in `.env` to enable it there too.

## Benchmarks Use the Sample Video

Benchmarks run on the sample video so results can be compared across machines. Every
`make benchmark-*` target, and `make consolidate-benchmarks`, refuses `CAMERA`:

```text
Benchmarks run on the sample video so results can be compared across machines.
CAMERA is for demos. To see this use case on your camera, run:
  make demo CAMERA=usb
```

## Troubleshooting

- **The picture is black or the pipeline restarts**: check the container log with
  `docker logs dlstreamer-pipeline-server`. Close other applications that hold the camera, for
  example a video call.
- **A camera is missing from the list**: it may only offer depth or infrared streams, or it is
  not a USB device (built-in MIPI cameras are not USB cameras). Use
  `CAMERA=/dev/videoN` if the node is a colour stream.
- **IP camera streams other than H.264**: the demo pipeline expects H.264. For other codecs, edit
  the pipeline as described in [Configure RTSP Camera Input](./configure-rtsp-camera.md).
- **Proxy**: the IP camera host is added to `no_proxy` for the pipeline server automatically.
