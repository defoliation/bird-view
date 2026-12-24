"""Console-only, explicit consent for ChatGPT recognition. Never handle account secrets."""

import hashlib
import json
import subprocess
import tempfile
import threading
from pathlib import Path

from birdview.camera.controller import InputError
from birdview.core.storage import optional, read, single_instance
from birdview.journal.trash import EDITION
from birdview.species import provider, worker
from birdview.species.service import candidates, history, submit


def eligible(lib):
    if not (lib.state / EDITION).is_file():
        return set()
    profiles, visits = worker.load_visible(lib.state)
    held = optional(lib.state / "species-held.json")
    return {(who, anchor) for who, anchor, _, _ in candidates(profiles, visits, lib.state, held)}


def selection_id(todo):
    return hashlib.sha256(json.dumps(sorted(todo)).encode()).hexdigest()


def activity(lib):
    folder = lib.state / "species-gpt"
    rows = []
    for path in sorted(folder.glob("job-*.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True)[
        :6
    ]:
        job = read(path)
        rows.append(
            {
                "time": job["started"][:19].replace("T", " "),
                "count": len(job["items"]),
                "complete": job["state"] == "done",
            }
        )
    return rows


def cli_available():
    try:
        provider.cli()
        return True
    except provider.InferenceIssue:
        return False


class Panel:
    def __init__(self, fleet, container=False):
        self.fleet = fleet
        self.container = container
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.connected = False
        self.auto = {}
        self.current = None
        self.message = "尚未授权，录像和个体建档仍在本地完成。"
        self.task = None
        self.login_proc = None
        self.timer = threading.Thread(target=self._poll, name="species-scheduler", daemon=True)
        self.timer.start()

    def _poll(self):
        while not self.stop.wait(8):
            self.poll_once()

    def poll_once(self):
        with self.lock:
            if self.current is not None or not self.connected:
                return
            for key in list(self.auto):
                try:
                    lib = self.fleet.get(key).lib
                    todo = eligible(lib) - self.auto[key]
                    if todo:
                        self._launch(
                            key,
                            lambda lib=lib, todo=todo, key=key: self._recognize(
                                key, lib, todo, True
                            ),
                        )
                        break
                except (InputError, OSError, ValueError, KeyError):
                    self.auto.pop(key, None)
                    self.message = "资料库暂不可用，已暂停自动识别。"

    def status(self, key):
        lib = self.fleet.get(key).lib
        with self.lock:
            done, uncertain = history(lib.state)
            todo = eligible(lib)
            return {
                "connected": self.connected,
                "available": cli_available(),
                "container": self.container,
                "auto": key in self.auto,
                "busy": self.current,
                "message": self.message,
                "completed": len(done),
                "uncertain": len(uncertain),
                "pending": len(todo),
                "selection": selection_id(todo),
                "history": activity(lib),
            }

    def _launch(self, key, work):
        if self.current is not None or self.stop.is_set():
            raise InputError("已有任务正在执行。")
        self.current = key
        self.message = "正在检查授权…" if key == "login" else "正在准备识别…"

        def execute():
            try:
                work()
            except provider.InferenceIssue as exc:
                # The provider raises only fixed, public error categories.
                self._failed(key, str(exc))
            except (subprocess.TimeoutExpired, TimeoutError):
                self._failed(key, "操作超时，已提交的任务请核对，未自动重发。")
            except Exception:  # noqa: BLE001 - never forward process errors or file paths
                self._failed(key, "操作未完成，请检查 Codex CLI、网络和本地模型。")
            finally:
                with self.lock:
                    self.current = None

        self.task = threading.Thread(target=execute, name="species-action", daemon=True)
        self.task.start()

    def _failed(self, key, text):
        with self.lock:
            self.auto.pop(key, None)
            if key == "login" or "登录" in text:
                self.connected = False
                self.auto.clear()
            self.message = text

    def _login(self):
        with tempfile.TemporaryDirectory(prefix="birdview-auth-") as tmp:
            folder = Path(tmp)
            try:
                provider.chatgpt_login(folder)
            except provider.InferenceIssue as exc:
                if isinstance(exc, provider.OtherLogin):
                    raise
                if self.container:
                    raise provider.InferenceIssue("请在容器内完成登录。") from None
                with self.lock:
                    if self.stop.is_set():
                        return
                    self.message = "请在本机打开的官方登录页完成授权。"
                    self.login_proc = subprocess.Popen(
                        [provider.cli(), "login"],
                        cwd=folder,
                        env=provider.environment(),
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                try:
                    self.login_proc.wait(timeout=180)
                finally:
                    with self.lock:
                        if self.login_proc.poll() is None:
                            self.login_proc.terminate()
                        self.login_proc = None
                provider.chatgpt_login(folder)
            with self.lock:
                self.connected = not self.stop.is_set()
                self.message = "已连接 ChatGPT。仅在你允许后发送鸟类裁图。"

    def _recognize(self, key, lib, todo, automatic):
        def cancelled():
            with self.lock:
                return (
                    self.stop.is_set() or not self.connected or (automatic and key not in self.auto)
                )

        def progress(text):
            with self.lock:
                if not cancelled():
                    self.message = text

        def send(data, batch):
            def classify(images, reserve):
                def checked():
                    with self.lock:
                        if cancelled():
                            raise provider.InferenceIssue("已取消后续发送。")
                        reserve()

                return provider.classify(images, checked)

            return submit(data, batch, recognize=classify)

        with single_instance(lib.state / "species.lock") as locked:
            if not locked:
                raise provider.InferenceIssue("这台摄像头已有识别任务。")
            worker.process(
                lib, progress, consent=True, selected=todo, send=send, cancelled=cancelled
            )

    def command(self, key, action, msg):
        with self.lock:
            ctrl = self.fleet.get(key)
            if action == "connect":
                if not cli_available():
                    raise InputError("未找到 Codex CLI，请先安装并确认可用。")
                if not self.connected:
                    self._launch("login", self._login)
            elif action == "disconnect":
                if self.current == "login":
                    raise InputError("请先完成或取消本机登录。")
                self.connected = False
                self.auto.clear()
                self.message = "已断开本次授权，未退出本机其他应用的登录。"
            elif action == "pause":
                self.auto.pop(key, None)
                self.message = "该摄像头自动识别已关闭。已发出的请求无法撤回。"
            elif action in ("identify", "enable"):
                if not self.connected or msg.get("consent") is not True:
                    raise InputError("请先连接 ChatGPT，并明确允许发送裁图。")
                if not ctrl.ready:
                    raise InputError("请先安装本地模型。")
                if not (ctrl.lib.state / EDITION).is_file():
                    raise InputError("请等待首次建档完成。")
                if action == "enable":
                    if self.current is not None:
                        raise InputError("请等待当前任务结束。")
                    # A new authorization never silently submits a backlog.
                    all_profiles = read(ctrl.lib.state / EDITION)["profiles"]
                    self.auto[key] = {(who, p["anchor"]) for who, p in all_profiles.items()}
                    self.message = "本次运行期间仅自动识别这台摄像头的新档案。"
                else:
                    todo = eligible(ctrl.lib)
                    if not todo:
                        raise InputError("没有待识别档案。")
                    if selection_id(todo) != msg.get("selection"):
                        raise InputError("待鉴定列表有变化，请刷新后重新确认。")
                    self._launch(key, lambda: self._recognize(key, ctrl.lib, todo, False))
            else:
                raise InputError("未知操作。")

    def close(self):
        self.stop.set()
        with self.lock:
            self.auto.clear()
            if self.login_proc and self.login_proc.poll() is None:
                self.login_proc.terminate()
        self.timer.join()
        if self.task:
            self.task.join()
