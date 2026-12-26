# 工程结构与验证

程序入口为 `src/birdview/__main__.py`。核心模块只接收调用方传入的库路径，不依赖当前工作目录。

| 模块 | 职责 |
| --- | --- |
| core | 定位数据目录、独立初始化、原子写入、进程锁、模型校验 |
| camera | 接入 RTSP、预览、断线恢复 |
| detection | 本地鸟类检测、停留判定和亮度策略 |
| recording | 关键帧预录、封装、历史复检 |
| recognition | 离线检测、位置追踪、羽纹、外观比对与轨迹衔接 |
| journal | 增量扫描、建档、人工复核、回收站、插画、统计与报表 |
| media | 浏览器预览和缩略图 |
| web | 离线模板、样式、交互脚本和按需 HTTP 服务 |
| species | 可选裁图、识种提供方、任务历史和重复提交保护 |
| desktop | 桌面事件循环和后台任务管理 |

## 技术选型

BirdView 以单机、单摄像头为使用场景。监测时优先保证录像连续，等文件写完后再做多鸟追踪、个体比对和预览转码。

```mermaid
flowchart TD
    A["RTSP 摄像头"] --> B["PyAV 取流"]
    B --> C["缓存原始视频包"]
    B --> D["解码并抽帧，YOLO11n 检测"]
    D --> E["确认停留"]
    E -->|触发保存| F["无声 MKV 原片"]
    C -->|从关键帧开始写入| F
    F --> G["多鸟追踪与 DINOv2 外观比对"]
    F --> H["H.264 MP4 预览"]
    G --> I["个体档案与来访统计"]
    I --> J["离线网页与 CSV 报表"]
    H -->|播放| K["浏览器"]
    J -->|浏览| K
```

### 为什么把录像和建档分开

[录像器](../src/birdview/recording/recorder.py)通过 PyAV 调用 FFmpeg 读取摄像头的视频流。程序把最近的原始视频包缓存在内存中，同时解码画面，按视频时间约每 0.2 秒抽一帧做检测。[停留判断](../src/birdview/detection/stay.py)要求 4 秒内在相近位置至少检出 3 次，首尾跨度至少 1 秒，且至少有一次达到较高置信度。这样能减少单帧误报，也可能漏掉快速飞过的鸟。

确认停留后，录像器从预录区间起点附近的可解码关键帧开始，把原始视频包直接封装为 MKV，省去实时重编码。写入期间使用 `.part` 后缀，正常收尾后改为 `.mkv`。[后台扫描器](../src/birdview/journal/watch.py)只处理已完成且文件名符合约定的录像。文件大小和修改时间都没变时，扫描器会复用已有的检测缓存。

[画面辅助追踪](../src/birdview/detection/stay.py)只延长已有录像。检测时取 192×108 灰度图，在最近几个目标区域检查局部纹理和位移。强检出或有效停留可更新参考，弱匹配不能无限延长 60 秒的追踪窗口。相似背景可能误延长，快速移动或遮挡仍可能造成分段。

[合并模块](../src/birdview/media/join.py)检查相邻原片的视频包和修改时间，写入临时 MKV，复查章节数、包数、内容摘要和时间戳后才发布。仅分段预览参与连播，网页下载使用合并原片。扫描不会调用云端识种。

[预览转码](../src/birdview/media/video.py)默认用 libx264 生成与原片分辨率相同的 H.264 MP4，方便浏览器播放和拖动进度条。转码会额外占用 CPU 和磁盘，预览文件也可能比原片大。排查存储占用时应同时查看 `recordings/` 和 `journal/视频/`。

### 三种识别分别回答什么问题

| 问题 | 实现与取舍 |
| --- | --- |
| 画面里有鸟吗？ | [YOLO11n](../src/birdview/detection/detector.py) 在实时监测时取鸟类得分最高的框，决定是否触发录像。建档时再从原片中[提取多个目标](../src/birdview/recognition/vision.py)，分别追踪同框的鸟。 |
| 它以前来过吗？ | [DINOv2 Small](../src/birdview/recognition/appearance.py) 从同一段轨迹中最多选取 6 个画面提取外观向量。[归档逻辑](../src/birdview/journal/catalog.py)结合外观相似度、颜色和同框约束决定是否归入已有档案。光照、姿态和遮挡都会影响结果，用户可[人工校正](library.md)。 |
| 它是什么鸟？ | 可选的[鸟种鉴定](../src/birdview/species/worker.py)通过 Codex CLI 发送局部拼图。由命令行显式执行 `birdview identify --send-crops` 或在控制台按设备确认后启动，可能消耗账号额度。普通扫描只读取已有结果。 |

两个本地模型都通过 ONNX Runtime 的 `CPUExecutionProvider` 运行。更换模型时，除了更新[模型清单](../src/birdview/core/models.json)中的来源、大小和 SHA-256，还要核对输入尺寸、预处理、输出张量和类别索引。哈希校验只能确认文件内容，模型行为仍需用样本验证。

### 控制台、数据与交付

- **界面与后台任务**　[控制台](../src/birdview/web/console.py)使用 Python 的 `ThreadingHTTPServer` 提供页面和 JSON 接口。[摄像头控制器](../src/birdview/camera/controller.py)把采集和建档放在后台线程中，网页关闭后仍可继续监测。实时预览轮询最新 JPEG，历史回放通过 HTTP 分段读取 MP4。每路单独预览与监测互斥，不同摄像头的控制器可并行工作。监测时从同一条解码流中保留最新帧，浏览器请求画面时才缩放、编码。隐藏画面不停止监测。
- **存储与恢复**　单机部署使用本地文件，省去数据库服务的安装和维护。程序将设置、档案索引和回收站状态写入 JSON，用 NumPy 把分析用的灰度帧压缩为 NPZ，再将统计结果导出为 CSV。[文件操作模块](../src/birdview/core/storage.py)通过临时文件替换和进程锁减少写入冲突。多个实例应使用独立数据目录，备份前先停止写入。
- **运行环境**　[项目依赖](../pyproject.toml)声明 Python 3.12 及以上。[Windows 启动器](../packaging/windows/launcher.py)用 Tkinter 管理本地服务并打开系统浏览器，打包使用 PyInstaller 和 NSIS。[容器](../Dockerfile)默认基于 Python 3.12 slim，直接启动控制台，无需桌面环境。普通源码镜像和离线镜像的模型准备方式见[部署指南](deployment.md)。

[建档流程](../src/birdview/journal/trash.py)先保存完整索引，再根据回收站状态生成可见档案和报表。把视频移入回收站后，页面会更新统计，原片和预览仍留在磁盘上，因此可以恢复记录。

## 本地测试

从 [贡献指南](../CONTRIBUTING.md) 安装测试工具，按[自动化说明](automation.md)执行完整检查。以下命令可单独运行测试与隐私检查。

在项目根目录运行，使用装有运行依赖的独立虚拟环境。测试在系统临时目录合成录像，不需要模型、摄像头或 GPT 账号。若 PATH 有 Node.js，测试还会校验生成页面的脚本交互。桌面和网页运行时都不需要 Node.js。

~~~powershell
$env:PYTHONPATH = (Resolve-Path .\src).Path
python -B -m unittest discover -s tests
python -B scripts/check_public.py
~~~

合成测试会注入检测信号，覆盖停止时间、重复扫描、统计、回环网页、视频分段读取、回收站、恢复和失败回滚。真实识别准确率、现场光照、跨设备播放和长时间运行需要另行验收。

## 构建与检查

使用 Python build 和 Hatchling。可在构建用的虚拟环境运行 `python -m pip install build hatchling`。请将构建目录放到项目之外，先确认其中没有别的包。

~~~powershell
$target = Join-Path $env:TEMP ('birdview-' + [guid]::NewGuid())
python -m build --outdir $target
Get-ChildItem -LiteralPath $target -File | ForEach-Object { python -B scripts/check_public.py $_.FullName }
~~~

`scripts/public-files.txt` 是经审查的源码清单。新增模块、模板或文档时先复核内容和忽略规则，再按文件名顺序更新清单。上游许可正文按固定哈希校验，不能用任意文本替代。

- `python -B scripts/check_public.py` 检查源码树中多余、缺失或含敏感模式的文件。
- `python -B scripts/check_public.py --staged --identity` 读取 Git 索引中实际将要提交的文件，同时检查提交及历史邮箱。此选项用于采用 GitHub noreply 邮箱的发布流程，检查日志不输出署名或邮箱。对外发布前还应人工核对显示名。
- `python -B scripts/check_public.py <文件名>` 分别校验源码 ZIP、sdist 和 wheel。请将构建产物置于源码树外。

发布前使用新虚拟环境安装 wheel，切换到空工作目录验证初始化、空库扫描与离线网页。不要从运行中的用户数据目录打包。

## 构建 Windows 安装程序

使用 Windows x64、PowerShell 7、含 Tk 的 Python 3.13、PyInstaller 和 NSIS 3 Unicode。先在独立虚拟环境中安装运行与构建依赖，确保 `makensis.exe` 在 PATH 中，或通过 `-MakeNSIS` 指定。

~~~powershell
python -m pip install -r requirements-tested.txt pyinstaller==6.22.3
.\packaging\windows\build.ps1 -Python (Get-Command python).Source
~~~

可用 `-OutputDir` 指定项目外的新目录。脚本会获取并校验通用模型，或通过 `-ModelDir` 指定已有的两份权重。使用新的空构建目录。构建脚本从实际安装的分发包和 NSIS 的 COPYING 文件收集许可，可用参数 `-NSISLicense` 指定该文件。请同时提供应用源码与媒体库源码，勿发布中间目录。`/NOINTEGRATION` 可用于在临时目录测试安装，避免写入快捷方式和卸载注册项。请勿在已安装的正式版本上使用该选项。

## 构建容器

`docker compose config --quiet` 校验配置，`docker compose build` 构建普通镜像。若要复现带权重的离线交付，可先在临时目录按模型清单准备两份经校验的通用模型。该目录只包含这两个文件和如下 Dockerfile。切勿使用用户数据目录作为构建上下文。

~~~dockerfile
FROM birdview:local
COPY bird.onnx dinov2-small.onnx /opt/birdview-models/
ENV BIRDVIEW_WEIGHTS=/opt/birdview-models
RUN python -c "from pathlib import Path; from birdview.core.models import MANIFEST, model_file; [model_file(Path('/opt/birdview-models'), n) for n in MANIFEST]"
~~~

在 Linux amd64 构建环境中从上述临时目录执行以下命令。离线版使用同一应用程序和权重，构建环境及具体分层可能不同。

~~~shell
docker build -t birdview:0.1.6-amd64 .
docker save -o BirdView-Docker-0.1.6-linux-amd64.tar birdview:0.1.6-amd64
~~~

配套的 `compose.offline.yaml` 在交付目录中命名为 `compose.yaml`。发布前请独立验证安装、播放、重启及模型校验，并逐项核对第三方许可和版本。

## 第三方许可和媒体源码

`scripts/collect_licenses.py` 在两种打包流程内生成组件版本和许可哈希清单。缺少所需许可时构建中止。Windows 的 Tcl 运行时若未附许可，脚本仅接受与其精确补丁版本相符的上游文本。

`python -B scripts/media_sources.py ../BirdView-Media-Sources-0.1.6.zip` 从锁定地址下载对应源码并逐项核对摘要。已有本地缓存可追加 `--cache` 和缓存目录以离线运行。更新依赖时需同步更新源文件清单、许可正文及其校验值，再从干净工作树重新构建和验证。
