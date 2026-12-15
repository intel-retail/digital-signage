# Changelog

All notable changes to this project are documented in this file.

## [2026.3] - December 2026

### Added
- Added `make demo` and a `CAMERA` setting (`usb`, `/dev/videoN`, or `rtsp://...`) to run the application on a USB or IP camera, with clear messages when a camera is missing or ambiguous; benchmark targets refuse `CAMERA` so results stay on the sample video. Intel NPU inference for AIG SDXL-Turbo image ads; video ads supported CPU and GPU, but not NPU. ([#155]) ([#114])
- Added AI-generated video ads using LTX-Video, exposed through the `trigger_video_ad` MCP tool and the AIG API. ([#114])
- Added MCP server tools for agent-driven ad selection and display control. ([#92])
- Added benchmarking for ad selection, generation, delivery, and browser rendering. ([#137]) ([#148])
- Added product-detection and ad-display events for external agents. ([#167])
- Added Intel NPU support to the AIG benchmark. ([#192])
- Added a deployment health check and in-repository agent guidance. ([#42])
- Added automated functional tests for deployment, configuration, ad workflows, and device support. ([#185])

### Changed
- `trigger_video_ad` accepts an optional `display_seconds` (bounded like the image-ad tools) so an agent can honour an operator's requested duration; it still defaults to `VIDEO_AD_DISPLAY_SECONDS`. ([#187])
- MCP read tools (`describe`, `get_current_ad`, `get_catalog`) return structured content with the `readOnlyHint` annotation; `select_dynamic_ad` refuses context values the rules file does not know and both image-ad tools bound `display_seconds`; agent event delivery is opt-in per type through `QSR_EVENT_TYPES`.
- Replaced the ASE ChromaDB backend with Qdrant. ([#118])
- Moved PID and AIG model downloads to the model-download microservice and consolidated model preparation into `make download_models`. ([#119])
- Updated AIG and web UI image tags to `2026.3.0`. ([#104])
- Updated Python dependencies across components, tests, and simulators. ([#151]) ([#143]) ([#136]) ([#133]) ([#107]) ([#106]) ([#94]) ([#65]) ([#53])
- Updated Docker Compose and GitHub Actions dependencies and scan actions. ([#150]) ([#142]) ([#141]) ([#132]) ([#126]) ([#122]) ([#121]) ([#110]) ([#99]) ([#98]) ([#97]) ([#96]) ([#89]) ([#76]) ([#73]) ([#71]) ([#69]) ([#67]) ([#60]) ([#52]) ([#50]) ([#49]) ([#48]) ([#47]) ([#46])
- Improved update and contributor workflows with grouped Dependabot updates, pip support, Ubuntu version filtering, CODEOWNERS, and a bug-report template. ([#108]) ([#51]) ([#45]) ([#123]) ([#124]) ([a527afc])
- Bound published ports to the configured host address, with loopback as the default. ([#161])
- Updated Digital Signage and supporting container image tags, including the DL Streamer Pipeline Server and model-download images. ([#162]) ([#163]) ([#176]) ([#199]) ([#201]) ([#202]) ([#206])
- Updated the PyTorch version used by AIG and refreshed the third-party software notices. ([#191]) ([#156])

### Removed
- Removed NVIDIA CUDA dependencies from the AIG image by switching to CPU-only PyTorch wheels. ([#183])

### Fixed
- Restored camera-driven ads after agent-triggered image or video ads ended and prevented stale agent images from reappearing after a video took over. ([6a74eaf]) ([6d48ef5]) ([b42e5a1]) ([5df4007])
- Fixed Coturn authentication and external address configuration for WebRTC clients. ([c14f8e2])
- Improved GPU ad workflow test reliability and diagnostics. ([#198])

### Security
- Fixed vulnerable package versions in AIG and web UI and resolved Bandit findings. ([#152]) ([#147])
- Added Zizmor scans, tightened CI workflow permissions, and added OpenSSF Scorecard checks. ([#134]) ([#130]) ([af27fb2]) ([3520213])
- Updated zlib and glibc in the web UI container to address Trivy findings. ([#203])
- Updated Python packages, Docker Compose dependencies, GitHub Actions, and MediaMTX. ([#158]) ([#159]) ([#160]) ([#165]) ([#166])

### Documentation
- Expanded documentation for MCP-based ad control, AI-generated video ads, model downloads, and performance benchmarking. ([#92]) ([#114]) ([#119]) ([#137]) ([#148])
- Updated documentation navigation and references, fixed docs build links, and added submodule-clone instructions. ([#87]) ([#144]) ([#153]) ([9c5a9de]) ([7770edb]) ([861c5fb])
- Added Ubuntu 26.04 deployment guidance, clarified Intel NPU setup, and documented how camera-driven ads resumed after agent ads ended. ([#163]) ([#200]) ([1a73b01])
- Updated the changelog and release notes, refreshed release references, and fixed documentation formatting and Mermaid diagrams. ([#154]) ([#175]) ([#182]) ([#186]) ([#190]) ([#205])
- Replaced the architecture diagrams with a single draw.io diagram covering MCP, video ads, Qdrant, and optional external event consumers, and removed the unused diagram assets. ([#219])

---
[#219]: https://github.com/intel-retail/digital-signage/pull/219
[#206]: https://github.com/intel-retail/digital-signage/pull/206
[#205]: https://github.com/intel-retail/digital-signage/pull/205
[#203]: https://github.com/intel-retail/digital-signage/pull/203
[#202]: https://github.com/intel-retail/digital-signage/pull/202
[#201]: https://github.com/intel-retail/digital-signage/pull/201
[#200]: https://github.com/intel-retail/digital-signage/pull/200
[#199]: https://github.com/intel-retail/digital-signage/pull/199
[#198]: https://github.com/intel-retail/digital-signage/pull/198
[#192]: https://github.com/intel-retail/digital-signage/pull/192
[#191]: https://github.com/intel-retail/digital-signage/pull/191
[#190]: https://github.com/intel-retail/digital-signage/pull/190
[#186]: https://github.com/intel-retail/digital-signage/pull/186
[#185]: https://github.com/intel-retail/digital-signage/pull/185
[#183]: https://github.com/intel-retail/digital-signage/pull/183
[#182]: https://github.com/intel-retail/digital-signage/pull/182
[#176]: https://github.com/intel-retail/digital-signage/pull/176
[#175]: https://github.com/intel-retail/digital-signage/pull/175
[#167]: https://github.com/intel-retail/digital-signage/pull/167
[#166]: https://github.com/intel-retail/digital-signage/pull/166
[#165]: https://github.com/intel-retail/digital-signage/pull/165
[#163]: https://github.com/intel-retail/digital-signage/pull/163
[#162]: https://github.com/intel-retail/digital-signage/pull/162
[#161]: https://github.com/intel-retail/digital-signage/pull/161
[#160]: https://github.com/intel-retail/digital-signage/pull/160
[#159]: https://github.com/intel-retail/digital-signage/pull/159
[#158]: https://github.com/intel-retail/digital-signage/pull/158
[#156]: https://github.com/intel-retail/digital-signage/pull/156
[#155]: https://github.com/intel-retail/digital-signage/pull/155
[#154]: https://github.com/intel-retail/digital-signage/pull/154
[#153]: https://github.com/intel-retail/digital-signage/pull/153
[#152]: https://github.com/intel-retail/digital-signage/pull/152
[#151]: https://github.com/intel-retail/digital-signage/pull/151
[#150]: https://github.com/intel-retail/digital-signage/pull/150
[#148]: https://github.com/intel-retail/digital-signage/pull/148
[#147]: https://github.com/intel-retail/digital-signage/pull/147
[#144]: https://github.com/intel-retail/digital-signage/pull/144
[#143]: https://github.com/intel-retail/digital-signage/pull/143
[#142]: https://github.com/intel-retail/digital-signage/pull/142
[#141]: https://github.com/intel-retail/digital-signage/pull/141
[#137]: https://github.com/intel-retail/digital-signage/pull/137
[#136]: https://github.com/intel-retail/digital-signage/pull/136
[#134]: https://github.com/intel-retail/digital-signage/pull/134
[#133]: https://github.com/intel-retail/digital-signage/pull/133
[#132]: https://github.com/intel-retail/digital-signage/pull/132
[#130]: https://github.com/intel-retail/digital-signage/pull/130
[#126]: https://github.com/intel-retail/digital-signage/pull/126
[#124]: https://github.com/intel-retail/digital-signage/pull/124
[#123]: https://github.com/intel-retail/digital-signage/pull/123
[#122]: https://github.com/intel-retail/digital-signage/pull/122
[#121]: https://github.com/intel-retail/digital-signage/pull/121
[#119]: https://github.com/intel-retail/digital-signage/pull/119
[#118]: https://github.com/intel-retail/digital-signage/pull/118
[#114]: https://github.com/intel-retail/digital-signage/pull/114
[#110]: https://github.com/intel-retail/digital-signage/pull/110
[#108]: https://github.com/intel-retail/digital-signage/pull/108
[#107]: https://github.com/intel-retail/digital-signage/pull/107
[#106]: https://github.com/intel-retail/digital-signage/pull/106
[#104]: https://github.com/intel-retail/digital-signage/pull/104
[#99]: https://github.com/intel-retail/digital-signage/pull/99
[#98]: https://github.com/intel-retail/digital-signage/pull/98
[#97]: https://github.com/intel-retail/digital-signage/pull/97
[#96]: https://github.com/intel-retail/digital-signage/pull/96
[#94]: https://github.com/intel-retail/digital-signage/pull/94
[#92]: https://github.com/intel-retail/digital-signage/pull/92
[#89]: https://github.com/intel-retail/digital-signage/pull/89
[#87]: https://github.com/intel-retail/digital-signage/pull/87
[#76]: https://github.com/intel-retail/digital-signage/pull/76
[#73]: https://github.com/intel-retail/digital-signage/pull/73
[#71]: https://github.com/intel-retail/digital-signage/pull/71
[#69]: https://github.com/intel-retail/digital-signage/pull/69
[#67]: https://github.com/intel-retail/digital-signage/pull/67
[#65]: https://github.com/intel-retail/digital-signage/pull/65
[#60]: https://github.com/intel-retail/digital-signage/pull/60
[#53]: https://github.com/intel-retail/digital-signage/pull/53
[#52]: https://github.com/intel-retail/digital-signage/pull/52
[#51]: https://github.com/intel-retail/digital-signage/pull/51
[#50]: https://github.com/intel-retail/digital-signage/pull/50
[#49]: https://github.com/intel-retail/digital-signage/pull/49
[#48]: https://github.com/intel-retail/digital-signage/pull/48
[#47]: https://github.com/intel-retail/digital-signage/pull/47
[#46]: https://github.com/intel-retail/digital-signage/pull/46
[#45]: https://github.com/intel-retail/digital-signage/pull/45
[#42]: https://github.com/intel-retail/digital-signage/pull/42
[c14f8e2]: https://github.com/intel-retail/digital-signage/commit/c14f8e20aab0b143d9068bdee7a076a68b485074
[5df4007]: https://github.com/intel-retail/digital-signage/commit/5df400761366370cc4bf21f9c25a0a4dc3fc6596
[1a73b01]: https://github.com/intel-retail/digital-signage/commit/1a73b018660c4e001a80779457391da8adb4a7ef
[b42e5a1]: https://github.com/intel-retail/digital-signage/commit/b42e5a131b23eccb4ff06233517981ed3055ed65
[6d48ef5]: https://github.com/intel-retail/digital-signage/commit/6d48ef59cd5948342e1e49a7162ec604da57a4c4
[6a74eaf]: https://github.com/intel-retail/digital-signage/commit/6a74eaf7ba45b7968fec4d2debfe39c1647b7f06
[a527afc]: https://github.com/intel-retail/digital-signage/commit/a527afc6df96ea6ff1fdf2042263b1de5f691c8c
[af27fb2]: https://github.com/intel-retail/digital-signage/commit/af27fb269881b41f04c7ca5d9ba7cf642759a001
[3520213]: https://github.com/intel-retail/digital-signage/commit/35202133ea7b8f86d33d2c922a06b01ffb8aa6a2
[9c5a9de]: https://github.com/intel-retail/digital-signage/commit/9c5a9defe576a8c4f5b133526e1172cffe537b26
[7770edb]: https://github.com/intel-retail/digital-signage/commit/7770edb0a42566fe705103175592f0f28c1dfb61
[861c5fb]: https://github.com/intel-retail/digital-signage/commit/861c5fbc789d085bde8a15b4e58275004eedae8c

---

## [2026.2] - September 2026

### Added
- Added multi-object detection and recency-based filtering in web UI, with configurable confidence and ad display timing controls. ([#13])
- Added WCL-based product label normalization and association lookup to improve ad selection and rotation behavior. ([#26])
- Added pull-request and security scan workflows, along with in-repo skills for changelog and release-note generation. ([#29]) ([#31]) ([#32])
- Added PTL driver support and GitHub governance templates for contributor workflows. ([a8fd2b7]) ([998f874])

### Changed
- Reorganized repository paths under configs and enabled nginx reverse proxy in the default Compose deployment. ([#28])
- Changed web UI and deployment runtime settings to use configurable parameters and localhost-based host access. ([#63]) ([#40])
- Updated container image details, DL Streamer baseline tag, and architecture assets used in documentation. ([#44]) ([a439412]) ([#37])
- Hardened zip-based deployment behavior by invoking cert-generation through shell, adding CA certificates, and enforcing startup script permissions. ([#66])

### Removed
- Removed the Basket simulation video from default PID resources. ([8eaca2c])

### Fixed
- Fixed AIG server API behavior and nginx runtime UID mapping in deployment. ([#78]) ([#75])
- Fixed OpenVINO tokenizer version mismatch and ChromaDB startup/runtime issues. ([#34]) ([ac8e48e])
- Fixed pillow version pinning mismatch in requirements. ([#8])

### Security
- Bumped key dependencies including urllib3, diffusers, pillow, requests, and flask across AIG and web UI components. ([#14]) ([#15]) ([#19]) ([#20]) ([#23]) ([#41]) ([be09a7e]) ([0f73556]) ([5d29dae]) ([75143e5]) ([60379d3])

### Documentation
- Added docs site structure and expanded user guides, including custom model usage notes, MediaMTX troubleshooting, and prepublishing review updates. ([#30]) ([#35]) ([#36]) ([#39])
- Updated contributing guidance documentation. ([e4816df]) ([2221c13])

---
[#8]: https://github.com/intel-retail/digital-signage/pull/8
[#13]: https://github.com/intel-retail/digital-signage/pull/13
[#14]: https://github.com/intel-retail/digital-signage/pull/14
[#15]: https://github.com/intel-retail/digital-signage/pull/15
[#19]: https://github.com/intel-retail/digital-signage/pull/19
[#20]: https://github.com/intel-retail/digital-signage/pull/20
[#23]: https://github.com/intel-retail/digital-signage/pull/23
[#37]: https://github.com/intel-retail/digital-signage/pull/37
[#39]: https://github.com/intel-retail/digital-signage/pull/39
[#40]: https://github.com/intel-retail/digital-signage/pull/40
[#41]: https://github.com/intel-retail/digital-signage/pull/41
[#44]: https://github.com/intel-retail/digital-signage/pull/44
[#63]: https://github.com/intel-retail/digital-signage/pull/63
[#66]: https://github.com/intel-retail/digital-signage/pull/66
[#75]: https://github.com/intel-retail/digital-signage/pull/75
[#78]: https://github.com/intel-retail/digital-signage/pull/78
[0f73556]: https://github.com/intel-retail/digital-signage/commit/0f735566bdeae7e2dc9b405f452c70af95ac3b9b
[2221c13]: https://github.com/intel-retail/digital-signage/commit/2221c130fc85977dadd83f0ef4cf3264074487db
[5d29dae]: https://github.com/intel-retail/digital-signage/commit/5d29dae79c0f739d7781f50891e43d946a383303
[60379d3]: https://github.com/intel-retail/digital-signage/commit/60379d301a6755e5f90748c609ded46ecb5ba3c2
[75143e5]: https://github.com/intel-retail/digital-signage/commit/75143e5d6e7298001a99b75448c8518c6e5413e7
[8eaca2c]: https://github.com/intel-retail/digital-signage/commit/8eaca2c8cc8d091b977039b3375c3ee9e15b5fa7
[998f874]: https://github.com/intel-retail/digital-signage/commit/998f874a2ad2fd2857d72aa53a22cc156648ad0e
[a439412]: https://github.com/intel-retail/digital-signage/commit/a439412be8a72d2d7d9869fe5ec336f6617f83c9
[a8fd2b7]: https://github.com/intel-retail/digital-signage/commit/a8fd2b731facad516823f1d2b9f90f79d0b6a378
[ac8e48e]: https://github.com/intel-retail/digital-signage/commit/ac8e48e32c0792d46f965bf61cd37a0eea8277f6
[be09a7e]: https://github.com/intel-retail/digital-signage/commit/be09a7e5cf171c50e27afc5a2543d92272699103
[e4816df]: https://github.com/intel-retail/digital-signage/commit/e4816df363bb793776dcb47b0e63467add27d4fc


## [1.0.0] - January 2026

### Added
- Added an option in PID scripts to remove components. ([f73a429])
- Added item video support in PID Docker Compose for the end-to-end demo. ([3968c0f])
- Added products, transactions, APIs, and MQTT pool support in PCA. ([c968ec7])
- Added the initial AIG implementation. ([fc253a1])
- Added the initial ASE implementation extending AIG. ([1e234f8])
- Added a step to enable RTSP camera at source. ([#26])
- Added AIG improvements to reduce memory consumption. ([#31])

### Changed
- Added the initial project structure. ([88b685b])
- Added the initial project push updates. ([df62472])
- Updated PID initial definition. ([e969259])
- Updated PID Docker Compose configuration. ([e3cb132])
- Updated PID certificate directory setup. ([2870e3a])
- Updated initial PID scripts. ([bc97fa8])
- Updated installPID dependency checks. ([906392e])
- Created the runPID script. ([3162794])
- Updated PID runScript with NPU user setup. ([891c230])
- Added the initial PCA Docker file and server setup. ([d44ba48])
- Updated PCA management scripts and transaction database integration. ([443fad9])
- Updated PCA MQTT topics with an initial approach. ([17a8615])
- Updated PCA weekly and weekly-hh24 product probability processing and API. ([3b722e4])
- Updated PCA association rules and APIs. ([13a92b8])
- Updated ASE API and sample data. ([0729a0c])
- Added BOR server and scripts for milestone 1. ([002eb38])
- Added a comprehensive digital signage system for context-aware cross-selling. ([c912c24])
- Updated architecture diagrams. ([#33])
- Updated RTSP pipeline for Axis camera. ([#34])
- Updated public ports and AIG export dependencies. ([#35])
- Merged main branch updates. ([0a3209e])
- Updated overview text. ([dcaff95])
- Addressed review comments. ([2c7e033])

### Removed
- Added confirmation before removing PID components. ([c0fa62e])

### Fixed
- Fixed a minor issue in runPID. ([64d0d54])
- Fixed a minor AIG issue in documentation-related updates. ([f7eeb67])
- Fixed a minor ASE issue in `testASE.py`. ([a0e70d8])
- Fixed font alignment of pre-defined ads in web UI. ([#25])
- Fixed database-related issues and third-party file updates. ([#30])
- Fixed the non-root user issue in Docker Compose. ([#36])
- Fixed support for devices without GPU or NPU. ([642d12e])
- Fixed alignment issues in `README.md`. ([6d76d37])
- Fixed minor documentation issues in `README.md`. ([a6b8947])

### Security
- Fixed Trivy and Bandit scan findings in digital signage. ([#24])
- Fixed Trivy scan findings in the AIG server. ([#28])
- Fixed Trivy Dockerfile configuration scan findings. ([#32])

### Documentation
- Updated `README.md` with PID scripts and outputs. ([e860e76])
- Updated PCA documentation. ([b0ec8d7])
- Updated AIG documentation and scripts. ([4a096ab])
- Updated ASE documentation. ([1514d4c])
- Updated BOR documentation. ([7cc9daa])
- Completed digital signage cleanup and documentation. ([#29])
- Updated `README.md`. ([eb36ee7])
- Updated `README.md`. ([69337a4])

---
[#24]: https://github.com/intel-retail/digital-signage/pull/24
[#25]: https://github.com/intel-retail/digital-signage/pull/25
[#26]: https://github.com/intel-retail/digital-signage/pull/26
[#28]: https://github.com/intel-retail/digital-signage/pull/28
[#29]: https://github.com/intel-retail/digital-signage/pull/29
[#30]: https://github.com/intel-retail/digital-signage/pull/30
[#31]: https://github.com/intel-retail/digital-signage/pull/31
[#32]: https://github.com/intel-retail/digital-signage/pull/32
[#33]: https://github.com/intel-retail/digital-signage/pull/33
[#34]: https://github.com/intel-retail/digital-signage/pull/34
[#35]: https://github.com/intel-retail/digital-signage/pull/35
[#36]: https://github.com/intel-retail/digital-signage/pull/36
[88b685b]: https://github.com/intel-retail/digital-signage/commit/88b685b6e251119d4c6b9231bf7a90d8632935f7
[df62472]: https://github.com/intel-retail/digital-signage/commit/df6247246979eca5deec8ecf46c3f73437f10257
[e969259]: https://github.com/intel-retail/digital-signage/commit/e969259afc3439bfaa5a2deb1fcedaa36e233e78
[e3cb132]: https://github.com/intel-retail/digital-signage/commit/e3cb1325a455fdd8a61a14067ab67c59036ed812
[2870e3a]: https://github.com/intel-retail/digital-signage/commit/2870e3a5538c512185cfc128d49932820ad62ac5
[bc97fa8]: https://github.com/intel-retail/digital-signage/commit/bc97fa8d7da478a3463337bb072dc7e789e8a2b4
[906392e]: https://github.com/intel-retail/digital-signage/commit/906392eb6b5262e0d6be26878b7df7ab4e2d35ee
[3162794]: https://github.com/intel-retail/digital-signage/commit/316279496d72c10f2c95931141464390cef68cf4
[f73a429]: https://github.com/intel-retail/digital-signage/commit/f73a429c119612a33a524c3ae9a244355d53f636
[64d0d54]: https://github.com/intel-retail/digital-signage/commit/64d0d54c9043d998ca843b71a2e2c52a03d766a6
[3968c0f]: https://github.com/intel-retail/digital-signage/commit/3968c0fe138eb477eb68458fd1ab5579122e4947
[e860e76]: https://github.com/intel-retail/digital-signage/commit/e860e766a626a82f047a0b6d7773eacab94634ca
[891c230]: https://github.com/intel-retail/digital-signage/commit/891c230ce7d0038096568d873ca31e585f72dec1
[c0fa62e]: https://github.com/intel-retail/digital-signage/commit/c0fa62eea5c8e94baf9e380bc4328b5dc19ea35e
[d44ba48]: https://github.com/intel-retail/digital-signage/commit/d44ba4834efebcc6dd9763fb517897bf6fd5f6ab
[443fad9]: https://github.com/intel-retail/digital-signage/commit/443fad90e1f793aa170e0c94723e54eb68fc1934
[17a8615]: https://github.com/intel-retail/digital-signage/commit/17a86152b7120a08e28598ea76713a1ac30c252b
[c968ec7]: https://github.com/intel-retail/digital-signage/commit/c968ec7bebd86c7c724fea5dd5e48bcc848279b2
[3b722e4]: https://github.com/intel-retail/digital-signage/commit/3b722e4d5fb515033df58168428e8510c1f00966
[13a92b8]: https://github.com/intel-retail/digital-signage/commit/13a92b86f61208882cbc675bba226822a5de15c1
[b0ec8d7]: https://github.com/intel-retail/digital-signage/commit/b0ec8d78ef7ad5c4daf33ec4d46e1d3cdff902e5
[fc253a1]: https://github.com/intel-retail/digital-signage/commit/fc253a1614162a7bc49cb5184f42aab446958546
[4a096ab]: https://github.com/intel-retail/digital-signage/commit/4a096ab4c776c90f7366f5b65c29aa0fac7fd741
[f7eeb67]: https://github.com/intel-retail/digital-signage/commit/f7eeb6746cddf1eee4c396dcc87115c47a4b31a9
[1e234f8]: https://github.com/intel-retail/digital-signage/commit/1e234f89c34460962553dc60ea3f73c5a750b43d
[a0e70d8]: https://github.com/intel-retail/digital-signage/commit/a0e70d8067e1733ae403802f801efac9c2861f13
[0729a0c]: https://github.com/intel-retail/digital-signage/commit/0729a0c49e8b3a1b44cb46b4f2c85ba487a53541
[1514d4c]: https://github.com/intel-retail/digital-signage/commit/1514d4ce2fe7776e5e901b3918fdd9eba8fcc991
[002eb38]: https://github.com/intel-retail/digital-signage/commit/002eb38519dc31b1ebcc1a00b727022ae379987f
[7cc9daa]: https://github.com/intel-retail/digital-signage/commit/7cc9daa15a3044eb8873701d024633119033648b
[c912c24]: https://github.com/intel-retail/digital-signage/commit/c912c24a0f6dff355ea8db7eb08922ef1ec3e621
[0a3209e]: https://github.com/intel-retail/digital-signage/commit/0a3209ee9efd2f77b9a7f00abb4f9f7f08571229
[642d12e]: https://github.com/intel-retail/digital-signage/commit/642d12eace094db9dd8e0d180f31f3ae5c0daee4
[6d76d37]: https://github.com/intel-retail/digital-signage/commit/6d76d371dd6cfa0c8a819f0268f6e62695f4d759
[eb36ee7]: https://github.com/intel-retail/digital-signage/commit/eb36ee7d4fbdfb94bc6add41f54fe8eaf493b152
[dcaff95]: https://github.com/intel-retail/digital-signage/commit/dcaff95b11f1f7c4bb994149e3480f9767eab219
[a6b8947]: https://github.com/intel-retail/digital-signage/commit/a6b89472f433b174d747408566cb404ce8cbc9b0
[2c7e033]: https://github.com/intel-retail/digital-signage/commit/2c7e0337cb72907bbcf1bf3e002f503dea9572d8
[69337a4]: https://github.com/intel-retail/digital-signage/commit/69337a47397132cfb402e5ed41a93b282a7be5ea