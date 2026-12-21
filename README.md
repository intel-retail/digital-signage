<!-- markdownlint-disable MD013 MD033 MD041 MD042 -->
<div align="center">

[![Pull Request](https://github.com/intel-retail/digital-signage/actions/workflows/pull-request.yaml/badge.svg)](https://github.com/intel-retail/digital-signage/actions/workflows/pull-request.yaml)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/intel-retail/digital-signage/badge)](https://securityscorecards.dev/viewer/?uri=github.com/intel-retail/digital-signage)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)

</div>

# Digital Signage: Context-Aware, Cross-Selling

## Overview
The Context-Aware, Cross-Selling Digital Signage application is a fully containerized edge AI solution for product detection and dynamic advertisement generation using Intel AI and media pipelines. Refer to the [Digital Signage user guide](./docs/user-guide/index.md) for details.

## Get Started

To see system requirements and step-by-step installation instructions, start here:

- [Get Started](docs/user-guide/get-started.md): Quickstart and detailed setup steps for local Docker Compose or Helm deployments.
- [System Requirements](docs/user-guide/get-started/system-requirements.md): Hardware and software prerequisites.

## Architecture and Functionality Overview

Refer to [Digital Signage: Context-Aware, Cross-Selling](./docs/user-guide/how-it-works.md).

## AI Agent Skills

This repository ships [Agent Skills](https://agentskills.io) in [.github/skills/](.github/skills/) so AI coding agents (GitHub Copilot, Claude Code, Cursor, and others) can deploy, operate, and modify the application. General agent guidelines live in [AGENTS.md](AGENTS.md), which the agent-specific entry points (`CLAUDE.md`, `GEMINI.md`, `.windsurfrules`, `.cursor/rules/`, `.github/copilot-instructions.md`) point to.

| Skill | Use it to |
|---|---|
| [digital-signage-user](.github/skills/digital-signage-user/SKILL.md) | Deploy, configure, verify, and troubleshoot the stack: model download, `.env`, `make up` failures, video and ad issues, inference device, RTSP camera, and the REST API. |
| [digital-signage-dev](.github/skills/digital-signage-dev/SKILL.md) | Change the code under `aig/` and `web-ui/`, the pipeline config, or nginx routing, following the repository's conventions and its live-API validation loop. |
| [generate-changelog](.github/skills/generate-changelog/SKILL.md), [generate-release-notes](.github/skills/generate-release-notes/SKILL.md) | Maintainer tooling: build `CHANGELOG.md` entries and release notes from git history. |

The deployment and development skills read the repository's `Makefile`, `.env`, and sources at runtime, so they work from a local checkout of this repository and can also be installed on their own, for example with `npx skills add intel-retail/digital-signage`. System requirements and prerequisites are taken from the published [user guide](docs/user-guide/get-started.md).

## Learn More

Additional how-to and deployment guides:

- [How to build from source](docs/user-guide/get-started/build-from-source.md): Build the project and download AI models.
- [How to configure predefined advertisements](docs/user-guide/how-to-guides/configure-predefined-ads.md): Set up static JPEG ads with product associations.
- [How to use a USB or IP camera for a demo](docs/user-guide/how-to-guides/configure-usb-camera.md): Run `make demo CAMERA=usb` (or `/dev/videoN`, or `rtsp://...`) on a live camera.
- [How to configure RTSP camera input](docs/user-guide/how-to-guides/configure-rtsp-camera.md): Use a live RTSP stream instead of simulation video.
- [How to change inference device](docs/user-guide/how-to-guides/change-inference-device.md): Switch between CPU, GPU, or NPU for PID and AIG.
- [How to switch simulation video](docs/user-guide/how-to-guides/switch-simulation-video.md): Replace the default simulation video with your own.
- [How to use Intel Geti exported model](docs/user-guide/how-to-guides/use-geti-model.md): Deploy custom object detection models from Intel Geti.

- **Release Notes**
  - [Release Notes](docs/user-guide/release-notes.md): Latest updates, improvements, and bug fixes.

