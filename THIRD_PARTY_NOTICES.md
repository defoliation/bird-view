# 第三方来源

BirdView 自有代码采用 [AGPL-3.0-only](LICENSE)。许可证正文来自 [SPDX License List](https://spdx.org/licenses/AGPL-3.0-only.html)。各项第三方内容保留其各自许可。

## 模型

源码树中 `src/birdview/core/models.json` 记录下载地址和摘要。安装包与镜像在许可目录中另附 `models.json`。模型文件按校验过的原始字节分发，源码包不含权重。

- 鸟类检测使用 [Ultralytics YOLO11n](https://github.com/ultralytics/assets/releases/tag/v8.3.0)，上游采用 AGPL-3.0，参见 [Ultralytics 许可条款](https://www.ultralytics.com/license)。
- 外观比对使用 [DINOv2 Small ONNX 转换版](https://huggingface.co/onnx-community/dinov2-small)。[原始 DINOv2 项目](https://github.com/facebookresearch/dinov2)以 Apache-2.0 发布代码和权重。本项目采用 ONNX Community 的转换文件，未进一步修改权重。随附原项目许可 DINOv2.txt 和 Apache-2.0.txt。

## 运行组件

安装时单独获取 [PyAV](https://github.com/PyAV-Org/PyAV)、[NumPy](https://github.com/numpy/numpy)、[ONNX Runtime](https://github.com/microsoft/onnxruntime)、[OpenCV](https://github.com/opencv/opencv-python) 和 [Pillow](https://github.com/python-pillow/Pillow)。日出日落和时区数据使用 [Astral](https://astral.readthedocs.io/) 和 [tzdata](https://pypi.org/project/tzdata/)。非 Windows 系统使用 [cryptography](https://cryptography.io/) 保存设备密码。桌面端使用 Python 的 Tk 接口。可选云端识种通过用户独立安装的 CLI 调用，没有捆绑 CLI 或账户信息。

## 构建工具和交付物

Windows 安装包使用 [PyInstaller](https://pyinstaller.org/) 和 [NSIS](https://nsis.sourceforge.io/) 构建。运行时包含 Python、Tcl/Tk、推理与媒体依赖。容器使用 Python slim 与 Debian 系统组件。离线安装包和离线容器均内置上方两份模型，与源码的内容不同。构建工具本身无需另装到用户电脑。

## 随包许可与对应源码

- BirdView 自有代码的完整源码在同版本的 `BirdView-Source-0.1.6.zip`。Windows 安装后在 `_internal/licenses` 查看许可，容器内在 `/opt/birdview-licenses` 查看。`inventory.json` 列出组件版本及每份文件的 SHA-256。Linux 基础系统的版权声明还保留在 `/usr/share/doc` 等系统目录中。
- 打包时从实际安装的 Python 分发包复制 LICENSE、COPYING、NOTICE、第三方声明等原始文件。Windows 另附 Python、Tcl/Tk、PyInstaller、NSIS 的相关文本。上游文本中的作者、联系方式和网址属于各自项目的原始署名。
- PyAV 19.1.0 使用 [pyav-ffmpeg 9.1-2](https://github.com/PyAV-Org/pyav-ffmpeg/tree/9.1-2) 的 FFmpeg 9.1，涉及 x264、x265 等编解码组件。Linux 版 OpenCV 的构建配方使用 FFmpeg 9.0.2。Windows 安装包排除了 OpenCV 可选的 FFmpeg 视频插件。BirdView 通过 PyAV 读取和写入视频。
- `BirdView-Media-Sources-0.1.6.zip` 收录 FFmpeg、x264、x265、相关依赖源码和上游构建脚本、补丁。归档内的 `media-sources.json` 逐项列出来源和摘要，和代码库 `scripts/media-sources.json` 一致。详见 [FFmpeg 分发说明](https://ffmpeg.org/legal.html)。
- 第三方内容保留各自条款。发布时将同版本应用源码、媒体源码、许可档案及校验清单与可执行文件放在同一下载位置。更换平台、运行库、模型或编译选项后，应重新核对各组件的来源与分发条件。
