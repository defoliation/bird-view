# 自动化与候选包

## 什么时候运行

| 入口 | 触发条件 | 结果 |
| --- | --- | --- |
| [CI](../.github/workflows/ci.yml) | 向 main 推送、创建或更新 PR、手动执行，或由打包流程调用 | 在 Windows 和 Linux 分别测试 Python 3.12、3.13，构建 Python 包并验证安装后的页面资源。独立任务检查两份 Compose 配置并构建普通容器。 |
| [Build candidates](../.github/workflows/package.yml) | 维护者手动执行 | 先跑 CI，再分别构建 Python、Windows、Docker 和媒体源码候选包。任一必需检查失败时不进入打包阶段。 |
| [本地检查](../scripts/verify.py) | 开发者执行 | 检查工作树、Git 索引、隐私、格式、依赖、模板、前后端和合成录像，无需上传代码。 |

工作流使用只读仓库权限，不保存检出凭据。普通 CI 不上传构建文件。手动构建默认也不保存。只有手动勾选 `retain_artifacts` 才会把各任务的候选文件保留在该次 Actions 运行中 7 天。公开仓库的产物应视作公开材料。工作流没有推送镜像、发布 Release、创建标签或上传 PyPI 的步骤。即使本地验证全部通过，也要在实际托管环境单独确认各任务结果。

## 本地检查

按 [贡献指南](../CONTRIBUTING.md) 设置独立虚拟环境并使用该环境的 Python。在项目根目录执行下列命令。完整检查需要 Git 与 Node.js。可额外使用 actionlint 校验工作流表达式和任务依赖。

~~~sh
python -B scripts/verify.py
actionlint .github/workflows/ci.yml .github/workflows/package.yml
~~~

测试在临时目录使用合成素材，覆盖同一路视频在监测时更新画面、隐藏与恢复显示、切换待机、停止保存、跨片追踪、回收站与隐私边界。真实设备、浏览器实际显示和宿主机重启须单独验证。当前维护者的发布流程还会执行 `python -B scripts/check_public.py --staged --identity`，检查个人 Git 署名时请同时人工核对显示名称。

## 本地构建

使用干净的源码副本，不要从运行实例、用户数据卷或已安装目录打包。输出路径必须在仓库外，并且是一个尚不存在的新目录。每个目标独立生成 `SHA256SUMS.txt`，中间文件不进入候选包。首次获取模型和媒体库源码时需要联网，文件按清单校验。

~~~sh
python -B scripts/package.py python --output ../candidate/python
python -B scripts/package.py media --output ../candidate/media
python -B scripts/package.py windows --output ../candidate/windows
python -B scripts/package.py docker --output ../candidate/docker
~~~

- **python** 在独立目录生成源码 ZIP、sdist 和 wheel。检查三种包的公开清单，并将 wheel 安装到临时位置，从项目目录外导入验证。
- **media** 按 `scripts/media-sources.json` 收集第三方媒体源码。`--media-cache` 可指定预先下载的目录，文件名与清单一致。
- **windows** 需要 Windows x64、含 Tk 的 Python 3.13、PowerShell 7 和 NSIS。可用 `--nsis` 指定 makensis.exe 路径。检查安装程序与校验值，并校验随包许可文件。发布前要在一次性环境验证实际安装、运行和卸载。
- **docker** 在 Linux amd64 构建离线镜像。脚本拒绝覆盖同名镜像，构建后会保留新标签。在不挂载运行卷且禁止联网的临时容器内加载两个模型，核对许可、控制台页面和遥测策略，验证通过后导出镜像与离线 Compose。使用 Docker 前需选择独立构建环境。可指定 `--engine wslc` 和自己的 `--session`。可用 `--base-image` 指定可信的 Python 3.12 slim 镜像，用 `--wheelhouse` 指定仅含可信 Linux amd64 CPython 3.12 依赖的离线目录。
- **模型缓存** 两种离线程序包均可用 `--model-dir` 指向只含已校验通用模型的目录。请勿提供实际资料库路径。不会拷贝缓存中的其他文件。

## 发布前核对

1. 在 `pyproject.toml` 更新版本，同步离线 Compose 标签、安装说明和更新日志。检查依赖版本与许可，确认同一份提交的四个任务都成功。
2. 对照 `scripts/public-files.txt` 复核新增文件。模板、文档、工作流和测试同样在公开范围内。检查工作树、暂存区以及干净克隆的测试结果。
3. 对照各目录里的校验清单复核签收文件。分别在空白目录和临时数据卷验证首次使用、重启后读取与回放，确认没有把测试数据写入包内。
4. 应用源码、组件许可、对应媒体源码和校验清单需要与两种程序包一起提供。正式上传前单独核对发布授权、远程仓库名称、许可证和签名状态。
