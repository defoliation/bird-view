# 窗台来客 · BirdView

[English](README.en.md)　·　[Windows 安装](#windows)　·　[Docker 部署](#docker)　·　[更新日志](CHANGELOG.md)　·　[参与贡献](CONTRIBUTING.md)

![BirdView 0.1.6，Windows x64、Docker amd64、Python 3.12+、AGPL-3.0-only](docs/images/platforms.svg)

**用多台 RTSP 摄像头记录窗外来客。** 鸟儿在窗外停下时，BirdView 会保存来访前后的录像。你可以翻看每只鸟的照片，回放它落下的那一刻，或查查它最常在几点出现。

只需一台支持 RTSP 的摄像头和一台保持唤醒的电脑或 NAS。录像和个体建档在本地完成，无需独立显卡或云端账号。

![监测中的控制台，左侧填写示例地址，右侧显示枝头的幼鸟与录像状态](docs/images/monitor.png)

*截图来自独立测试环境。画面由公共领域照片生成，设备地址、昵称、时间和来访记录均为示例。[素材来源](#演示素材)*

## 从这里开始

> 本分支为 0.1.6 开发版。定时启停和加密记住密码可通过源码使用。下方已发布的 0.1.5 下载包不含这两项功能。

**[下载 BirdView 0.1.5](https://github.com/defoliation/bird-view/releases/tag/v0.1.5)**　安装包和离线镜像均包含两个本地模型。只有源码时可[用 Docker 构建](#docker)或[直接运行 Python](#开发者从源码启动)。

| 使用环境 | 要找的文件 | 第一步 |
| --- | --- | --- |
| Windows 电脑 | [BirdView-Setup-0.1.5-x64.exe](https://github.com/defoliation/bird-view/releases/download/v0.1.5/BirdView-Setup-0.1.5-x64.exe) | [双击安装](#windows)，打开「窗台来客」 |
| Linux 主机或 NAS（amd64） | [BirdView-Docker-0.1.5-linux-amd64.tar](https://github.com/defoliation/bird-view/releases/download/v0.1.5/BirdView-Docker-0.1.5-linux-amd64.tar) 和配套的 [compose.yaml](https://github.com/defoliation/bird-view/releases/download/v0.1.5/compose.yaml) | [导入离线镜像](#docker) |
| 开发和二次开发 | [BirdView-Source-0.1.5.zip](https://github.com/defoliation/bird-view/releases/download/v0.1.5/BirdView-Source-0.1.5.zip) 或本仓库 | [准备开发环境](CONTRIBUTING.md) |

Windows 安装程序尚未签名，请从本仓库下载并核对 [SHA256SUMS.txt](https://github.com/defoliation/bird-view/releases/download/v0.1.5/SHA256SUMS.txt)。每个实例可同时监测多台摄像头。不同实例请分配独立的数据目录、端口和卷。

### Windows

启动程序后，浏览器会打开控制台。**最小化桌面小窗口即可继续监测。** 关闭网页不影响录像，退出小窗口会停止服务。首次安装和升级说明见 [Windows 指南](docs/deployment.md#windows-x64)。

### Docker

在离线包的 `Docker` 目录执行以下命令。

~~~sh
docker load -i BirdView-Docker-0.1.5-linux-amd64.tar
docker compose up -d
~~~

如果只有源码，在含 Dockerfile 的项目根目录执行 `docker compose up -d --build`。这种方式首次需要联网下载依赖，在控制台点击「下载模型」后才能监测。

打开 [本机控制台](http://localhost:8787/)，首次访问时设置管理密码。默认只向本机开放。访问无桌面的 NAS、修改端口或配置自动监测，请看 [Docker 部署指南](docs/deployment.md)。

### 第一次连接摄像头

1. 在摄像头的管理软件中启用 RTSP。分开填写主机地址、端口、取流路径、设备账号和密码。主机地址栏只填 IP 或主机名。
2. 点击「测试连接」确认画面。需要调整角度时可以打开「实时预览」，完成后先停止预览。
3. 在「定时启停」中选择城市，或选「自定义经纬度」填写坐标和时区。新设备默认从日出前 30 分钟监测到日落后 30 分钟。已有设备保留原模式。
4. 默认勾选「加密记住密码」。点击「保存设置」或「开始监测」后，下次密码留空即可。勾选「服务启动后自动按计划监测」可在服务重启后恢复计划。
5. 点击「开始监测」。时段外会待机，次日自动恢复。需要全天取流可选「全天监测」。[时段和密码说明](docs/deployment.md#定时启停和密码)。
6. 确认有鸟停留后，程序会尽量保留出现前和离开后各约 10 秒。等待录像和后台分析结束，点击「鸟类档案」回看。

监测时「隐藏画面」只影响当前页面。控制台短暂断连会提示正在重连，超过 3 秒没有新帧便隐藏旧画面。待机和停止时会立即清屏。

## 设置

**摄像头设置**　点击「＋ 添加摄像头」命名设备，再填写地址并测试。各设备可分别保存连接设置、设置监测时段和光线阈值、预览和启停。切换顶部的摄像头只改变当前查看的画面，其他监测继续。右上方「鸟类档案」打开当前摄像头的独立档案。窗口关闭会停止全部监测。

**AI 设置**　默认关闭。Windows 或本机源码运行需要预先安装可用的 Codex CLI。点击「连接 ChatGPT」复用本机登录，未登录时在本机完成官方浏览器授权。连接账号本身不发送图片。可针对所选摄像头手动识别待鉴定档案，或单独开启「自动识别新档案」。两种操作都需确认发送裁图和可能的额度消耗。自动模式不补发历史档案。服务重启后需要重新授权。点击「断开授权」停止所有摄像头的后续发送，保留系统 Codex 登录。标准 Docker 镜像未内置 Codex CLI。

## 录像和回放

- 鸟低头或暂时识别不到时，程序会对比它刚才所在的位置、局部画面和先前背景。每次有效检出后，画面最多辅助追踪 60 秒。失去支持后继续录像约 10 秒。
- 在本版本的资料库运行 `birdview scan` 或启动后台扫描，可自动检查历史片段。确认重叠后，程序会跳过重复帧并生成带章节的合并原片，保留每一份原始录像。
- 网页默认合并展示，点击「从头连播」或选择分段。「查看原始分段」可以逐段管理。复核过的时间缺口会标出缺失秒数，不会生成缺失画面。
- 录像和档案等列表可切换时间顺序，偏好保存在当前浏览器。同一浏览器更换访问地址或端口后可能需要重新选择。

## 翻看窗台来访记录

**都有谁来过？** 按个体浏览，切换插画和实拍，或按时间找到某天的录像。默认展示至少有一次停留超过 5 秒的档案，短暂入镜也能单独查看。

![三个虚构个体的档案卡片，含插画、首次及末次出现时间和录像数量](docs/images/journal.png)

**几点最常来？** 点开某只鸟，查看 24 小时来访分布、停留时长和关联视频。示例中的「晴岚」在 5 天内来了 11 次，其中 4 次在早上 7 点到 8 点之间。

![虚构个体晴岚的详情，展示代表画面、来访天数、时长和按小时分布](docs/images/visit.png)

个体归档是基于外观的推测。相似的鸟可能归入同一份档案，同一只鸟也可能被分开。请结合实拍核对，必要时[人工校正](docs/library.md)。鸟种鉴定是独立的可选功能，明确授权后才会外发裁图，详情见 [隐私说明](SECURITY.md)。

## 隐私与备份

- 录像不含声音。画面、报表、设备设置和备份都可能含有个人信息。不要公开运行目录、完整日志或未经处理的截图。
- 应用在加载 ONNX Runtime 前禁用默认遥测。手机共享默认关闭，请只在可信网络内启用。
- 升级前先停止写入并备份整个资料库。详见 [安装与备份](docs/deployment.md) 和 [第三方许可](THIRD_PARTY_NOTICES.md)。

## 数据在哪里

Windows 默认使用 `%LOCALAPPDATA%\BirdView`。运行 `birdview init` 可显示实际目录。可在首次启动前将 `BIRDVIEW_HOME` 设为独立空目录的绝对路径。程序拒绝接管已有内容的未标记目录。每个命令和桌面程序应使用同一数据目录。

| 子目录 | 内容 |
| --- | --- |
| `recordings` | 无声原始录像，合并件和清单在 `合并录像/` |
| `journal` | 生成的网页、报表、视频预览、实拍图和插画 |
| `settings` | 保存的设备设置、控制台密码校验值及可选人工校正 |
| `state` | 索引、特征、识别任务、回收站状态和锁 |
| `models` | 源码运行时的模型。安装包和离线镜像另有内置模型目录 |
| `cameras/<编号>/` | 附加摄像头的独立资料库。沿用主资料库模型 |

预览保留原片分辨率，可能比原片大。合并件另外占用空间。详见[合并规则与缺口复核](docs/library.md#录像合并与复核)。可用空间低于 2 GiB 会停止录像。回收站只改变可见性，不释放空间。请保护和备份整个数据目录。当前版本没有自动清理或导入旧数据的功能。

## 常用命令

安装后用 `python -m birdview` 或虚拟环境中的 `birdview` 执行。

| 命令 | 用途 |
| --- | --- |
| `console` | 打开与安装包相同的浏览器控制台服务，访问本机 8787 端口 |
| `desktop` | 打开桌面控制窗口，也是默认入口 |
| `scan` | 离线建档，增加 `--watch` 可持续检查新录像 |
| `filter` | 重新检查停留情况，导出筛选表 |
| `serve` | 在本机随机端口打开网页服务，Ctrl+C 退出 |
| `models --check` | 验证模型大小和 SHA-256 |

桌面「手机共享」仅在指定网卡地址上临时开启。扫码后输入窗口显示的账号和随机密码。共享界面关闭后停止接受连接。访问和原片下载限制见 [隐私说明](SECURITY.md)。

## 技术选型

Windows 安装版和 Docker 版共用一套浏览器控制台。模型就绪后，检测、录像和个体建档都在本机完成，无需独立显卡或云端账号。

| 环节 | 采用的技术 | 用途 |
| --- | --- | --- |
| 控制台 | Python 标准库 HTTP 服务、原生 HTML / CSS / JavaScript | 配置摄像头、测试画面、启停监测和回看档案，运行时无需 Node.js |
| 视频采集与回放 | RTSP over TCP、PyAV / FFmpeg | 原始视频流保存为无声 MKV，另生成 H.264 MP4 供浏览器播放 |
| 本地识别 | ONNX Runtime（CPU）、YOLO11n、DINOv2 Small | YOLO11n 找鸟，DINOv2 提取外观特征，辅助判断是否为同一个体 |
| 图像处理 | OpenCV、NumPy、Pillow | 计算画面亮度、衔接运动轨迹、裁剪并生成预览图 |
| 数据存储 | 本地文件、JSON、NPZ、CSV | 保存录像、档案和分析缓存，导出统计表，无需部署数据库 |
| 打包与部署 | Tkinter、PyInstaller、NSIS、Docker Compose | Windows 提供桌面控制窗口和安装程序，容器通过命名卷保留用户数据 |

[技术选型与取舍](docs/development.md#技术选型) · [运行依赖](pyproject.toml) · [模型清单](src/birdview/core/models.json) · [可选云端识种与隐私](SECURITY.md)

## 开发者从源码启动

项目要求 Python 3.12 或更高版本。以下 PowerShell 命令在仓库外建立虚拟环境，安装程序和模型，然后启动浏览器控制台。

~~~powershell
python -m venv ..\birdview-env
$py = (Resolve-Path ..\birdview-env\Scripts\python.exe).Path
& $py -m pip install -c requirements-tested.txt .
& $py -m birdview init
& $py -m birdview models
& $py -m birdview models --check
& $py -m birdview console
~~~

访问 [本机控制台](http://localhost:8787/)。端口被占用时可改用 `console --port 9876`。模型合计约 95 MiB，`models` 会联网下载，也可按[清单](src/birdview/core/models.json)手动放置。`models --check` 仅在本机校验。

[工程结构与测试](docs/development.md) · [自动化打包](docs/automation.md) · [数据与校正](docs/library.md) · [贡献指南](CONTRIBUTING.md) · [许可证](LICENSE)

## 演示素材

控制台和详情截图中的[东蓝鸲幼鸟](https://commons.wikimedia.org/wiki/File:Eastern_bluebird_juvenile_%2853068949618%29.jpg)与[东蓝鸲成鸟](https://commons.wikimedia.org/wiki/File:Eastern_bluebird_%2854563149454%29.jpg)由 Courtney Celley / USFWS 拍摄，来源页面标为公共领域。档案插画由 BirdView 根据示例特征在本地绘制。模拟数据只用于说明界面，不代表模型准确率或真实观测结果。

源码仓库只包含经审核的演示截图，不含模型权重、原始照片、运行数据或安装程序。
