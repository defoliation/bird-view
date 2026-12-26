# BirdView · 窗台来客

[简体中文](README.md) · [Windows](#windows) · [Docker](#docker) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)

![BirdView 0.1.6 · Windows x64 · Docker amd64 · Python 3.12+ · AGPL-3.0-only](docs/images/platforms.svg)

**Turn an RTSP camera into a bird journal.** Capture a visit, replay the arrival, and find out when a familiar bird tends to return. Detection and appearance matching run locally on the CPU. The interface is in Simplified Chinese.

![Camera settings and an active recording in the BirdView browser console](docs/images/monitor.png)

## Get started

> This branch contains the 0.1.6 development version. Scheduled monitoring and encrypted device passwords require the new source. The published 0.1.5 packages linked below lack these features.

[Download BirdView 0.1.5 for Windows or Docker](https://github.com/defoliation/bird-view/releases/tag/v0.1.5). Verify the checksums in `SHA256SUMS.txt` before installation. Monitor multiple cameras in one console. Separate instances must have their own ports and data directories.

### Windows

Run `BirdView-Setup-0.1.5-x64.exe`. This unsigned preview includes the models and runtime. Open BirdView and leave the small launcher window running. You can minimize it or close the browser without stopping monitoring.

### Docker

For the offline Linux amd64 package, run these commands in the `Docker` folder containing the image and companion Compose file.

~~~sh
docker load -i BirdView-Docker-0.1.5-linux-amd64.tar
docker compose up -d
~~~

To build from source instead, run `docker compose up -d --build` in the repository root. Open [the console](http://localhost:8787/) and create an administrator password. The source build also needs a one-time download via **下载模型**. The default port is bound to loopback.

### Connect your camera

1. Enable RTSP on the camera. Enter the host, port, stream path and device credentials separately.
2. Click **测试连接** to check a frame. Stop any standalone preview. Under **定时启停**, select a city or enter coordinates and the camera time zone. New cameras start 30 minutes before sunrise and stop 30 minutes after sunset by default. Existing cameras keep their previous mode.
3. With **加密记住密码** checked, **保存设置** or **开始监测** encrypts the password locally. Leave the field blank to reuse it. Select **服务启动后自动按计划监测** to resume monitoring when the service starts.
4. Click **开始监测** and keep the service running. Outside the selected window, BirdView closes the stream and waits for the next start. Fixed hours, light-based standby and continuous monitoring are also available.
5. Click **鸟类档案** after a visit to view the journal. Use **停止并保存** to finalize the current clip.

BirdView tries to keep ten seconds before and after each visit. Clips are silent. Browser previews consume extra space. The recycle bin hides entries and keeps the originals. Stop writes before backing up the entire data directory or Docker volume.

## Camera and AI settings

Add and name cameras under **摄像头设置**. Each camera has its own monitor, recording folder, journal, statistics and recycle bin. Use the camera picker to switch views without stopping the other streams. The original library remains the primary camera.

Under **AI 设置**, connect a local ChatGPT session through Codex CLI. Sending cropped images requires separate consent. Choose a single batch of pending profiles or opt in to new profiles for the selected camera until the service restarts. Disconnecting stops future submissions across all cameras and keeps the system CLI login. The default Docker image does not include Codex CLI.

## Recording and playback

After a confirmed visit, the recorder compares local image patches for up to 60 seconds during detection dropouts. It still keeps about ten seconds after the last evidence of a bird.

A scan checks older clips in this library for matching video packets. Chaptered MKV copies use additional disk space. The journal can play related clips in order, skip overlapping footage and show reviewed gaps. Use the segment selector to jump to a clip, or switch back to the original list. Shared downloads follow the original-file permission. Sort preferences are stored by browser origin.

## Explore the journal

![Three fictional visitor profiles with on-device illustrations and visit counts](docs/images/journal.png)

Open a profile to compare sightings, arrival times and visit lengths. Grouping is tentative. Similar birds may be merged or one individual may be split into several profiles.

![Example profile and arrival time distribution](docs/images/visit.png)

The screenshots use a fictional host and synthetic visits. The [juvenile](https://commons.wikimedia.org/wiki/File:Eastern_bluebird_juvenile_%2853068949618%29.jpg) and [adult](https://commons.wikimedia.org/wiki/File:Eastern_bluebird_%2854563149454%29.jpg) Eastern bluebird photographs are public-domain works by Courtney Celley / USFWS. No household camera footage is included.

## Privacy and development

Cloud species identification is optional. The explicit `identify --send-crops` command sends cropped images to an external service and may consume account quota. Do not share real camera URLs, logs, screenshots or recordings in public issues.

See the [deployment guide](docs/deployment.md), [privacy notes](SECURITY.md), [build and test guide](docs/automation.md), [third-party notices](THIRD_PARTY_NOTICES.md) and [AGPL-3.0-only license](LICENSE).
