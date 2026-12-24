# 参与 BirdView

欢迎修正文档、补充设备兼容性信息、提交问题或改进代码。第一次参与可以先用合成样本跑通测试，无需接入真实摄像头。

## 反馈问题

先搜索已有 Issue。设备连接或实时画面问题请选择「摄像头与画面」，其他异常请选择「故障报告」，新用法请选择「功能建议」。提供版本、运行平台、能复现的最短步骤和预期行为。说明问题发生在测试连接、独立预览、光线待机、监测、录像还是回放阶段。

**请勿公开**实际地址、完整 RTSP 链接、设备账号、密码、管理码、二维码、实拍、家庭环境、原始日志或个人档案。示例地址用 `camera.invalid`，图片用合成素材。公开 Issue 和 PR 都会留下历史记录。涉及隐私或安全的问题请先阅读 [隐私说明](SECURITY.md)，有私密报告入口时使用该入口。否则只公开请求私下联系，不要附带敏感细节。

## 创建开发环境

使用 Python 3.12 或 3.13、Git 和 Node.js 22 或 24。Node.js 用于网页测试。将虚拟环境和构建输出放在仓库外，避免它们进入公开文件检查。请为本地试运行设置独立的空数据目录，切勿指向正在监测的资料库。

Windows PowerShell

~~~powershell
python -m venv ..\birdview-env
$py = (Resolve-Path ..\birdview-env\Scripts\python.exe).Path
& $py -m pip install -r requirements-dev.txt
& $py -B scripts/verify.py
~~~

Linux

~~~sh
python3 -m venv ../birdview-env
../birdview-env/bin/python -m pip install -r requirements-dev.txt
../birdview-env/bin/python -B scripts/verify.py
~~~

开发测试使用临时目录、合成视频与回环端口。完整检查需要 Node.js，不需要真实录像、模型或云端账号。只跑 Python 测试可参考[开发文档](docs/development.md)。

## 提交变更

1. 从最新的 `main` 创建主题分支。先检查 `git status --short --branch`，保留已有改动。每个 PR 解决一个问题。
2. 修改行为时补充对应回归测试。修复实时画面时验证监测中的画面会更新、隐藏后录像继续，以及断流和停止时不再显示旧画面。
3. 新增或移除文件时逐项审查 `.gitignore`、`scripts/public-files.txt` 及相关构建清单，使用正斜杠并按路径排序。不要从运行目录批量生成白名单。
4. 更新受影响的文档。用户可见的变化写在 [CHANGELOG.md](CHANGELOG.md) 的「尚未发布」下。新增依赖时核对平台、许可、来源和遥测设置。
5. 运行 `scripts/verify.py`，仅暂存准备提交的文件，检查 `git diff --cached`。运行 `python -B scripts/check_public.py --staged`，再核对 Git 署名和邮箱。希望隐藏真实邮箱时，按 GitHub 账号设置使用自己的 noreply 地址。
6. 通过 PR 说明验证环境、结果与未验证部分。Windows、Docker、真实设备和云端鉴定是不同的验证范围。不要把模拟测试写成真机验收。

提交的原创修改遵循项目的 [AGPL-3.0-only](LICENSE)。引入外部素材前请确认授权并附来源。请勿在普通 PR 中提交生成的安装程序、模型、发布归档或第三方私有数据。

更多信息见 [自动化与候选包](docs/automation.md) 和 [运行数据说明](docs/library.md)。
