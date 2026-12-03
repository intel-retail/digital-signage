# Release Notes: Digital Signage

## Version 2026.3.0

**Release Date:** December 2026

This release introduces **AI-generated video ads**, **agent-driven MCP controls**, and **performance benchmarking**, along with Qdrant-backed ad search (replacing ChromaDB with the Qdrant vector database), centralized model downloads, and various fixes and documentation improvements.

**New**

- **Experimental AIG NPU Support**: image ads using SDXL-Turbo can run on Intel NPU with `AIG_INFERENCE_DEVICE=NPU`; video ads support CPU and GPU, but not NPU.
- **AI-Generated Video Ads**: added LTX-Video generation through an MCP tool, supporting catalog products and text descriptions. The AIG API also generates looping video ads from text descriptions.
- **Agent-Driven Ad Controls**: added MCP tools to trigger, clear, inspect, and dynamically select displayed ads.
- **Performance Benchmarking**: added timing instrumentation and reports for ad selection, generation, delivery, and browser rendering.
- **Agent Events**: external agents can receive notifications when products are detected and ads are displayed.

**Improved**

- **Ad Search**: replaced the ChromaDB backend with Qdrant.
- **Model Preparation**: moved PID and AIG model downloads to the model-download microservice and unified the download workflow.
- **Dependencies**: updated Python, Docker Compose, and GitHub Actions dependencies across the project.
- **Security**: updated vulnerable `mcp` and `setuptools` packages, resolved Bandit findings, and added Zizmor and OpenSSF Scorecard checks. Updated zlib and glibc packages in the web UI container to address security findings.
- **Documentation**: expanded guidance for MCP, video ads, model downloads, and benchmarking. Added Ubuntu 26.04 deployment guidance.
- **Deployment Diagnostics**: added a stack health check for containers, logs, and endpoints, plus automated functional tests.
- **Network Defaults**: published ports now bind to loopback by default; remote access requires configuring a reachable host address.

**Fixed**

- **Documentation Navigation**: fixed table-of-contents and link issues, and added instructions for cloning the benchmarking submodule.
- **Ad Playback**: camera-driven ads resume when agent-triggered image or video ads end. An older image ad no longer reappears after a newer video ad takes over.
- **WebRTC Connectivity**: corrected TURN authentication and external address configuration so remote clients can use the relay.

---

## Version 2026.2.0

**Release Date:** September 2026

This release introduces **multi-object detection with priority-based ad selection**,
**WCL integration for improved product matching**, and **CI/CD GitHub Actions workflows**,
along with deployment hardening, expanded user-guide coverage, and various dependency
upgrades and bug fixes.

**New**:

- **Multi-Object Detection**: the web UI now tracks detected objects across a configurable
  number of recent frames and selects the highest-value item for ad generation, with
  configurable ad display duration, confidence threshold, and a new portrait-mode template.
- **WCL Integration**: web UI label normalization maps detected labels to CSV product keys
  using a first-time high-price priority strategy followed by rotation with anti-repeat logic;
  HTTP connections to AIG and ASe are now reused for improved throughput.
- **CI/CD Workflows**: added a GitHub Actions PR workflow that builds images, downloads
  models, and deploys and undeploys the stack, alongside a reusable scans workflow running
  Trivy, Bandit, ClamAV, Docker Bench Security, CodeQL, and Pylint.

**Improved**:

- **Repository Structure**: PID configuration, models, and videos moved under `configs/pid/`;
  Makefile, Docker Compose mounts, and documentation updated to reflect the new layout.
- **Nginx**: the nginx reverse proxy service is now active in the Docker Compose deployment.
- **AIG Container**: AIG base image updated to Ubuntu 24.04 with aligned container and
  dependency versions.
- **Web UI Runtime Configuration**: web UI now uses configurable runtime parameters
  from environment settings, with matching updates in Compose, CI workflows, and
  troubleshooting guidance.
- **Deployment Hardening**: hardened repository download and extraction handling in
  container build and deployment flows to reduce risk from malformed zip payloads.
- **PTL Platform Support**: added Intel PTL platform drivers for the AIG module.
- **Configurable AIG Inference Steps**: AIG inference steps are now configurable via
  the environment.
- **Documentation**: expanded the user guide with setup, API reference, troubleshooting,
  custom-model usage notes, and an updated architecture diagram.
- **Security**: fixed a vulnerability in web UI request handling; upgraded urllib3,
  diffusers, pillow, requests, and flask to latest available versions.

**Fixed**:

- **ChromaDB Startup**: fixed a connectivity issue that prevented the ASe service from
  starting correctly.
- **AIG API Proxy Routing**: fixed AIG API endpoint behavior behind nginx so
  proxied requests and swagger-triggered calls resolve to the correct service routes.
- **Nginx Runtime User**: fixed nginx container runtime user mapping to UID 2999 for
  consistent execution in the deployed stack.
- **Tokenizer Compatibility**: fixed an openvino-tokenizers version mismatch in AIG
  requirements and model inference dependency alignment.

---

## Version 1.0.0

**Release Date:** June 2026

This is the initial pre-production release of the **Context-Aware, Cross-Selling Digital
Signage** application, introducing the **full end-to-end containerized stack**, **AIG memory
optimizations**, **container security hardening**, and comprehensive documentation.

**New**:

- **Product Identification (PID)**: DL Streamer Pipeline Server with YOLO11s object
  detection publishing results via MQTT, with support for file-based simulation video
  and RTSP live camera input including hardware-optimized decoding for Axis cameras.
- **Advertise Image Generator (AIG)**: dynamic advertisement generation using Stable
  Diffusion XL Turbo (OpenVINO™ int8) and all-MiniLM-L12-v2 sentence embeddings, with
  logo, slogan, and price overlays; lazy-loaded initialization and post-inference model
  unloading reduce runtime memory from ~10 GB to ~2 GB.
- **Advertise Searcher (ASe)**: ChromaDB-backed vector search for predefined advertisements
  via REST API endpoints.
- **Business Offer Recommendations (BOR)**: server and scripts for product association
  rules, weekly and hourly product probability models, transaction database, and
  MQTT-based integration.
- **Product Category Association (PCA)**: association rules engine with product and
  transaction APIs, weekly and weekly-hh24 probability processing, and MQTT topic
  management.
- **Web UI**: browser-based interface serving a live WebRTC video stream alongside
  dynamically generated or predefined advertisements, with Intel One Mono Bold font
  for price and label overlays.
- **Supporting Services**: MediaMTX for WebRTC relay, Mosquitto MQTT broker, ChromaDB
  vector database, COTURN TURN server, and nginx reverse proxy.
- **iGPU/NPU Device Detection**: Docker Compose device mounts for DRI and ACCEL are
  conditional, falling back gracefully on systems without GPU or NPU.

**Improved**:

- **Security**: all services run as non-root users with dedicated accounts,
  no-new-privileges option enforced, read-only filesystems applied to ChromaDB and
  other containers, public ports bound to localhost, broad device mounts replaced with
  specific mappings, and Trivy, Bandit, and Docker Bench Security findings resolved.
- **Documentation**: comprehensive README with quick-start, system requirements,
  architecture overview, and advanced configuration; RTSP camera enablement steps added;
  legacy install scripts removed in favour of unified Makefile-based workflows;
  third-party license documentation added.
