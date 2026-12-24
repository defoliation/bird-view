# BirdView · 窗台来客

[简体中文](README.md) · [Windows](#windows) · [Docker](#docker) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)

![BirdView 0.1.4 · Windows x64 · Docker amd64 · Python 3.12+ · AGPL-3.0-only](docs/images/platforms.svg)

**Turn an RTSP camera into a bird journal.** Capture a visit, replay the arrival, and find out when a familiar bird tends to return. Detection and appearance matching run locally on the CPU. The interface is in Simplified Chinese.

![Camera settings and an active recording in the BirdView browser console](docs/images/monitor.png)

## Get started

Version **0.1.4** is a local release candidate. No GitHub release has been published yet. Verify the checksums in `SHA256SUMS.txt` before installation. Use one camera per instance, with separate ports and data directories for separate instances.

### Windows

Run `BirdView-Setup-0.1.4-x64.exe`. This unsigned preview includes the models and runtime. Open BirdView and leave the small launcher window running. You can minimize it or close the browser without stopping monitoring.

### Docker

For the offline Linux amd64 package, run these commands in the `Docker` folder containing the image and companion Compose file.

~~~sh
docker load -i BirdView-Docker-0.1.4-linux-amd64.tar
docker compose up -d
~~~

To build from source instead, run `docker compose up -d --build` in the repository root. Open [the console](http://localhost:8787/) and create an administrator password. The source build also needs a one-time download via **下载模型**. The default port is bound to loopback.

### Connect your camera

1. Enable RTSP on the camera. Enter the host, port, stream path and device credentials separately.
2. Click **测试连接** to check a frame. Stop any standalone preview before monitoring. **保存设置** saves the connection details without the device password.
3. Select **开始监测** to start. If light-based standby is enabled, two bright samples are required. Uncheck **按光线启停** for continuous monitoring.
4. Click **鸟类档案** after a visit to view the journal. Use **停止并保存** to finalize the current clip.

BirdView tries to keep ten seconds before and after each visit. Clips are silent. Browser previews consume extra space. The recycle bin hides entries and keeps the originals. Stop writes before backing up the entire data directory or Docker volume.

## New in 0.1.4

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
