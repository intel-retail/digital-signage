# How It Works

This page describes the end-to-end processing pipeline of the Digital Signage application:
video stream ingestion, product detection, the three ways an advertisement can be produced
(camera-driven image ads, agent-triggered image ads, and agent-triggered video ads), and
delivery to the browser.

## High-Level Architecture

The application consists of three main microservices: the DL Streamer Pipeline Server (PID),
the AIG server (which hosts ASe and the image and video ad generators), and the Web UI (which
also hosts the MCP server). Supporting services (Mosquitto, Qdrant, MediaMTX, nginx, and
optional COTURN) connect them via MQTT and REST APIs. The `model-download` service runs once
to prepare models, and optional external consumers (for example, agents or other applications)
can subscribe to Web UI events. Dashed lines in the diagram mark optional or setup flows.

![Digital Signage Architecture](./_assets/digital-signage-latest-arch-drawio.svg "digital signage architecture")

## Ad Types and Triggers

The Web UI can put three kinds of advertisement on screen. They differ in what triggers them,
where the content comes from, and how long they stay visible.

| Ad type | Trigger | Content source | Visible for |
| ------- | ------- | -------------- | ----------- |
| Camera-driven image ad | A product is detected in the video stream | Predefined image from ASe/Qdrant, else a SDXL-Turbo image from AIG | Until the next camera-driven ad replaces it |
| Agent-triggered image ad | MCP tools `trigger_ad` or `select_dynamic_ad` | Same as camera-driven image ad | `display_seconds` (default 60), then the display returns to the camera-driven ad |
| Agent-triggered video ad | MCP tool `trigger_video_ad` | Predefined video file, else a LTX-Video clip from AIG | `VIDEO_AD_DISPLAY_SECONDS`, looping, then the display returns to the camera-driven ad |

Video ads are never produced by the camera-driven flow. The MCP tool `clear_ad` cancels any
agent-triggered ad, including one still being generated. See
[Use MCP Agent Tools](./how-to-guides/use-mcp-agent-tools.md) for the tool reference and
[MCP Server Architecture](./how-to-guides/mcp-server-architecture.md) for the internals.

## Camera-Driven Image Ad Flow

### 1. Detection Ingestion from PID

- PID runs DL Streamer Pipeline Server with a YOLO model to identify products in each video frame.
- Detection results (labels + confidence scores) are published to an MQTT topic.
- The Web UI subscribes to this MQTT topic and ingests the incoming labels.
- Incoming labels are normalized to lowercase before any further processing.

### 2. Temporal Filtering and Confidence Gating

- The Web UI maintains a short rolling history of recent detection frames.
- A label is considered eligible only if it appears in at least **N** recent frames, where N is configured by `OBJECT_RECENCY_FRAME_COUNT`.
- The label's average confidence across those frames must also reach the configured threshold (`OBJECT_CONFIDENCE_THRESHOLD`).
- A message with no detections clears the history, so a product must be seen again for N frames before it can trigger an ad.

This prevents one-off false positives from triggering unwanted ad generation.

After an ad is generated, further detections are ignored until `TIME_TO_DISPLAY_AD_SECONDS` has elapsed.
Detections are also ignored while an agent-triggered image ad is being generated, so the agent request gets its turn.

### 3. Mapping Labels to Provisioned Products

- Eligible labels are matched against `web-ui/ProductAssociations.csv`.
- Labels that do not appear in the CSV are discarded.
- Duplicates are removed so each product appears once in the candidate set.

### 4. Product Selection Strategy

When multiple products are eligible, the following prioritization applies:

| Scenario            | Strategy                                                                     |
| ------------------- | ---------------------------------------------------------------------------- |
| New arrivals        | Prefer products that were not in the previous detection set.                 |
| First-time products | Prioritize products never shown before, ordered by highest configured price. |
| Rotation mode       | Prefer products shown less frequently across candidates.                     |
| Repeat prevention   | Avoid the most recently selected product when alternatives exist.            |

### 5. Ad Variant Selection per Product

- A product can have multiple rows in `ProductAssociations.csv`, each representing a different ad variant.
- For repeated appearances of the same product, the Web UI avoids reusing the same variant index consecutively when alternatives are available.

### 6. Predefined Ad First, Dynamic Ad Fallback

For each selected product:

1. The Web UI queries ASe (`POST /ase/predef/query/ad`) with the text `<product> and <cross-sell>` for a matching predefined advertisement.
2. If Qdrant returns a match whose cosine similarity reaches `ASE_QDRANT_SCORE_MIN_THRESHOLD`, that predefined ad is used and the price, promo, frame, logo, and slogan overlays are drawn on it.
3. If no predefined ad matches, or the ASe query fails, the Web UI calls AIG (`POST /aig/minf/`) to generate a dynamic advertisement with SDXL-Turbo, using the configured text, promo, price, and slogan payload.

Predefined images listed in the `pre_defined_ad_image` column of `ProductAssociations.csv` are stored in Qdrant when the Web UI starts.
See [Configure Predefined Ads](./how-to-guides/configure-predefined-ads.md).

The result is a JPEG that is published as the current camera-driven ad (see [Delivery to Browser Clients](#delivery-to-browser-clients)).

## Agent-Triggered Image Ads

An MCP client (for example an LLM agent) can override the camera-driven ad with an image ad.
Both tools return immediately; the ad is generated in a background thread and goes live when it is ready.
They use the same predefined-first, dynamic-fallback logic as [step 6](#6-predefined-ad-first-dynamic-ad-fallback).

| Tool | How the product is chosen | Notes |
| ---- | ------------------------- | ----- |
| `trigger_ad` | The caller names a catalog product. | Optional `promo_text` and `slogan` replace the CSV values for this ad. Unknown names return the list of valid products. |
| `select_dynamic_ad` | The caller supplies a shopping context (`weather`, `demand`, `age_mix`, `daypart`) and `web-ui/context_rules.json` maps it to a product. | The rule that matches the most context fields wins. With no match, `default_product` is used. At least one context field is required. |

Common behavior:

- The ad stays on screen for `display_seconds` (default 60). It is not tied to the camera-driven ad cadence.
- The camera-driven ad that was current before the override is not replaced. When the override ends, it is shown again.
- A request that arrives while another image ad is generating waits up to about 6 seconds for its turn. The camera-driven flow pauses meanwhile. If the turn does not come, the call fails as a busy error.
- `select_dynamic_ad` with `benchmark=true` runs synchronously and reports the ad source (`predefined` or `aig`) and the total time.

## Video Ads

The MCP tool `trigger_video_ad` shows a short looping video. It takes exactly one of two inputs:

| Input | Video source | Overlays |
| ----- | ------------ | -------- |
| `item` (catalog product) with a provisioned video | Predefined file from `web-ui/pre-defined-ads/`, named in the `pre_defined_ad_video` CSV column. Served directly with no AIG call. | None; the file is shown as is |
| `item` (catalog product) without a provisioned video | LTX-Video clip generated by AIG (`POST /aig/mvid/`) from the product's `dynamic_ad_prompt` plus a motion-oriented style suffix. | Price, promo, frame, and logo on every frame |
| `description` (free text) | LTX-Video clip generated from the text exactly as given. No predefined-video lookup. | None |

Details:

- Predefined videos can be `.mp4`, `.webp`, or `.gif`. A file longer than `VIDEO_AD_DISPLAY_SECONDS` (plus 0.5 s), unreadable, or in another format is skipped at startup, so the product falls back to generation.
- Generated clips are encoded by AIG as an animated WEBP that loops for `AIG_VIDEO_LOOP_SECONDS`. Keep this equal to `VIDEO_AD_DISPLAY_SECONDS`.
- Generation runs in the background. On an Intel iGPU with the default `f16` precision it takes about 25-30 seconds. The first request also loads the video model unless `AIG_PRELOAD_VIDEO_MODEL=true`. See [Change Inference Device](./how-to-guides/change-inference-device.md#video-precision-and-preloading).
- The video model runs on CPU or GPU, selected by `AIG_VIDEO_INFERENCE_DEVICE`. NPU is not supported for video and falls back to GPU.
- A call is rejected if a video ad is still playing (the error reports the seconds remaining) or another video is still generating.
- While a video is generating, the display keeps showing image ads. When the video is ready it ends any agent-triggered image ad that is still showing, and a newer video also discards an image ad still generating.

## Display Precedence and Concurrency

At any moment the browser is shown the highest-priority ad that is live:

```mermaid
flowchart TD
    A[Browser polls for an ad] --> B{Video ad live?}
    B -- yes --> V[Show video ad]
    B -- no --> C{Agent image ad live?}
    C -- yes --> I[Show agent image ad]
    C -- no --> D[Show latest camera-driven ad]
```

- Image generation is serialized by one lock shared by the camera-driven flow and the agent image tools. The camera-driven flow yields to a waiting agent request.
- Video generation uses a separate lock, because it runs on a different model.
- `clear_ad` clears both override types at once and discards any generation still in flight. The AIG request itself cannot be aborted, so a new trigger can be briefly rejected as busy until the abandoned request finishes.
- The `get_current_ad` tool reports which state is active: `camera`, `generating`, `agent`, `video_generating`, `video`, or a cancelling state after `clear_ad`.

## Delivery to Browser Clients

- Each browser client polls the Web UI endpoint `GET /get_current_advertisement` every 2 seconds, passing its `client_id` and the size of its display area. The size is used to scale overlay text and spacing in newly generated ads.
- The response is `200` with the ad (`image/jpeg` for images; `video/mp4`, `image/webp`, or `image/gif` for videos), or `204` when there is nothing new for that client.
- A camera-driven ad and a video ad are each delivered once per client ID. The browser keeps showing the last ad on `204`; a video loops in the player until the next ad replaces it.
- An agent-triggered image ad is returned on every poll while it is live.
- While a video is live, image ads are withheld (`204`) so the display does not switch to an image mid-clip. When the override ends, every client receives the latest camera-driven ad again.
- The `X-Generation-Time` response header describes where the ad came from, for example `Dynamic ad generated in 4.20 seconds`, and is shown in the page.
- `TIME_TO_DISPLAY_AD_SECONDS` controls how often a new camera-driven ad is generated.

## Overlays

Every ad that is built from the catalog uses the same overlay vocabulary: price (bottom right), promo banner (bottom center), logo (top left), slogan (top right), and a double-border frame. Which overlays appear depends on the ad source:

| Ad source | Price | Promo | Frame | Logo | Slogan |
| --------- | :---: | :---: | :---: | :--: | :----: |
| Predefined image | Yes | Yes | Yes | Yes | Yes |
| Generated image | Yes | Yes | Yes | Yes | Not drawn |
| Generated video from `item` | Yes | Yes | Yes | Yes | Not drawn |
| Predefined video | No | No | No | No | No |
| Generated video from `description` | No | No | No | No | No |

The slogan is currently not drawn on AIG-generated images or video frames, so a `slogan` value passed to `trigger_ad` is visible only on predefined image ads.

## Events

The Web UI emits two events, written to the `web-ui` log as `SIGNAGE_EVENT {json}` lines and optionally pushed to an agent when `QSR_EVENTS_URL` is set.

| Event | Emitted when |
| ----- | ------------ |
| `product_detected` | A product passes the recency and confidence checks, then again only after it was absent for `QSR_EVENT_DETECTION_COOLDOWN_SECONDS`. |
| `ad_displayed` | An ad goes live. `media` is `image` or `video`, `variant` is `predefined` or `generated`, and `trigger` is `camera` or `agent`. |

An image ad is announced when a display client is first served it. An image that is superseded, hidden behind a video, or cleared before it is served produces no event.
Fields and settings are described in [Use MCP Agent Tools](./how-to-guides/use-mcp-agent-tools.md#events).

## Failure Behavior

| Condition | Result |
| --------- | ------ |
| ASe predefined-ad query fails or finds no match | The ad is generated by AIG instead. |
| AIG generation fails | No new ad is published and the previous ad stays on screen. |
| Detected label is not in `ProductAssociations.csv` | The label is ignored. |
| Agent tool receives an unknown item, missing arguments, or both `item` and `description` | The call fails as an MCP tool error (`isError`), so the agent can tell it was not executed. |
| Image or video generation is already in progress | The agent call fails with a busy error; retry after a few seconds. |
| `context_rules.json` is missing or invalid | `select_dynamic_ad` is unavailable; every other flow is unaffected. |
| `mcp` package missing or port 5100 cannot be bound | Only the MCP server is disabled; the camera-driven flow keeps running. |

## Inputs Affecting Behavior

| Input                            | Purpose                                                                                                                       |
| -------------------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| `web-ui/ProductAssociations.csv` | Defines products, pricing, promo text, slogans, cross-sell targets, dynamic prompts, and optional predefined image and video filenames (`pre_defined_ad_image`, `pre_defined_ad_video`). |
| `web-ui/pre-defined-ads/`        | Optional predefined assets: JPEG/JPG images and MP4/WEBP/GIF videos.                                                          |
| `web-ui/context_rules.json`      | Maps a shopping context to a product for `select_dynamic_ad`, with a `default_product` fallback.                              |
| `OBJECT_CONFIDENCE_THRESHOLD`    | Minimum average detection confidence for a label to be eligible.                                                              |
| `OBJECT_RECENCY_FRAME_COUNT`     | Minimum number of recent frames in which a label must appear.                                                                 |
| `TIME_TO_DISPLAY_AD_SECONDS`     | Minimum interval in seconds between camera-driven ad generations.                                                             |
| `VIDEO_AD_DISPLAY_SECONDS`       | How long a video ad stays live. Must match `AIG_VIDEO_LOOP_SECONDS`; also the maximum length of a predefined video.           |
| `ASE_QDRANT_SCORE_MIN_THRESHOLD` | Minimum cosine similarity for a Qdrant result to count as a predefined-ad match.                                              |
| `AIG_INFERENCE_DEVICE`           | Device for image generation (`CPU`, `GPU`, or `NPU`).                                                                         |
| `AIG_VIDEO_INFERENCE_DEVICE`     | Device for video generation (`CPU` or `GPU`). Must match the AIG server's video model device.                                 |
| `AIG_PRELOAD_IMAGE_MODEL`        | Loads and warms up the image model at AIG start (default `true`; needs `AIG_KEEP_MODEL_IN_MEMORY=true`).                      |
| `AIG_PRELOAD_VIDEO_MODEL`        | Loads the video model at AIG start instead of on the first video request.                                                     |
| `QSR_EVENTS_URL`                 | Optional endpoint that receives `product_detected` and `ad_displayed` events.                                                 |
