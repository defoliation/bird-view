"""A single camera session with independent monitoring, frame and journal state."""

import io
import json
import re
import threading
import time
from dataclasses import replace
from pathlib import Path

import av

from birdview.camera import schedule, vault
from birdview.camera.preview import preview
from birdview.camera.rtsp import Camera, monitor
from birdview.core.models import MANIFEST, install, verified
from birdview.core.storage import atomic, optional
from birdview.journal.watch import run as scan


class InputError(ValueError):
    """Only literal, privacy-safe messages should reach the user."""


def parse(msg):
    def field(name, limit):
        value = msg.get(name, "")
        if not isinstance(value, str) or len(value) > limit or any(ord(c) < 32 for c in value):
            raise InputError("输入内容过长或包含控制字符。")
        return value

    host = field("host", 253).strip()
    port = msg.get("port", 554)
    path = field("path", 512).strip()
    level = msg.get("level", 65)
    if not host or "://" in host or "@" in host or "%" in host:
        raise InputError("请单独填写主机名或 IP，不要粘贴完整 RTSP 地址。")
    if type(port) is not int or not 1 <= port <= 65535:
        raise InputError("端口范围是 1 到 65535。")
    if type(level) is not int or not 9 <= level <= 255:
        raise InputError("开启亮度范围是 9 到 255。")
    if any(type(msg.get(k, False)) is not bool for k in ("light", "autostart")):
        raise InputError("监测模式无效。")
    camera = Camera(host, field("user", 128), field("password", 512), port, path)
    try:
        camera.uri()
    except ValueError as exc:
        raise InputError("请检查地址和取流路径。路径应以 / 开头。") from exc
    return camera, level if msg.get("light", True) else None


class Controller:
    def __init__(self, library, *, secret=None, model_owner=None):
        self.lib = library
        self.secret = Path(secret) if secret else None
        self.file = library.settings / "camera.json"
        self.device_id = library.root.name if model_owner else "main"
        self.vault_root = model_owner.lib.root if model_owner else library.root
        self.has_password = bool(self._raw().get("sealed"))
        self.plan = None
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.quit = threading.Event()
        self.task = None
        self.frame = None
        self._latest = None
        self._last = -1
        self._encode = threading.Lock()
        self.serial = 0
        self.mode = "idle"
        self.note = "填写摄像头信息，测试画面后即可开始监测。"
        self.error = False
        self.journal = "正在读取档案"
        self.model_owner = model_owner
        self._ready = model_owner is None and all(
            verified(self.lib.models / name) for name in MANIFEST
        )
        self.watcher = threading.Thread(
            target=scan,
            args=(self.lib,),
            kwargs={"watch": True, "stop": self.quit, "report": self._journal},
            name="journal",
        )
        self.watcher.start()
        saved = self.config()
        if saved.get("autostart"):
            try:
                if not (self.secret or self.has_password):
                    raise InputError("自动监测未启动，请先保存设备密码。")
                self.command("start", saved, restoring=True)
            except (InputError, OSError) as exc:
                self.note = str(exc) if isinstance(exc, InputError) else "无法读取摄像头设置。"
                self.error = True

    @property
    def ready(self):
        return self.model_owner.ready if self.model_owner else self._ready

    @ready.setter
    def ready(self, value):
        self._ready = value

    def _raw(self):
        try:
            raw = optional(self.file)
            return raw if isinstance(raw, dict) else {}
        except (OSError, ValueError):
            return {}

    def config(self):
        raw = self._raw()
        # The API never returns a password, ciphertext or key material.
        return {
            k: raw[k]
            for k in (
                "host",
                "port",
                "user",
                "path",
                "light",
                "level",
                "autostart",
                "schedule",
                "remember",
            )
            if k in raw
        }

    @staticmethod
    def _same_target(camera, raw):
        return all(raw.get(k) == getattr(camera, k) for k in ("host", "path", "port", "user"))

    def _connect_password(self, camera, raw):
        if camera.password:
            return camera
        if raw.get("sealed") or self.secret:
            if not self._same_target(camera, raw):
                raise InputError("连接信息已变化。请重新输入此设备的密码。")
            if raw.get("sealed"):
                try:
                    password = vault.unseal(raw["sealed"], camera, self.device_id, self.vault_root)
                except vault.VaultError as exc:
                    raise InputError(str(exc)) from None
            else:
                try:
                    password = self.secret.read_text("utf8").rstrip("\r\n")
                except (OSError, ValueError):
                    raise InputError("无法读取摄像头密码文件。") from None
            camera = replace(camera, password=password)
        return camera

    def _save(self, camera, level, plan, msg, raw):
        query = camera.path.partition("?")[2]
        if "%" in camera.path or (
            "?" in camera.path
            and not re.fullmatch(
                r"(?i)(?:channel|subtype|stream|profile)=\d+(?:&(?:channel|subtype|stream|profile)=\d+)*",
                query,
            )
        ):
            raise InputError("含查询参数或编码字段的路径仅供本次连接，不会保存。")
        settings = {
            "host": camera.host,
            "port": camera.port,
            "path": camera.path,
            "user": camera.user,
            "light": level is not None,
            "level": msg.get("level", 65),
            "autostart": msg.get("autostart", False),
        }
        if plan is not None:
            settings["schedule"] = plan
        remember = msg.get("remember", bool(raw.get("sealed")))
        if "remember" in msg or raw.get("sealed"):
            settings["remember"] = remember
        if remember:
            if camera.password:
                try:
                    settings["sealed"] = vault.seal(camera, self.device_id, self.vault_root)
                except vault.VaultError as exc:
                    raise InputError(str(exc)) from None
            elif raw.get("sealed"):
                if not self._same_target(camera, raw):
                    raise InputError("连接信息已变化。请输入新密码或取消记住密码。")
                settings["sealed"] = raw["sealed"]
        if settings["autostart"] and not (self.secret or settings.get("sealed")):
            raise InputError("启动后自动监测需要加密保存密码或挂载密码文件。")
        atomic(self.file, json.dumps(settings, ensure_ascii=False))
        self.has_password = bool(settings.get("sealed"))
        self.note = (
            "设置已保存，设备密码已加密。" if self.has_password else "设置已保存，未保存设备密码。"
        )
        self.error = False

    def _journal(self, text):
        if text.startswith(("识别 ", "转换 ")):
            text = text[:2] + "新录像中"
        with self.lock:
            self.journal = text

    def _clear_frame(self):
        self.frame = None
        self._latest = None
        self._last = -1

    def _observe(self, frame):
        """Sample the existing stream without blocking the recorder on an encoder."""
        with self.lock:
            if frame is None or self.stop.is_set() or self.mode != "start":
                self._clear_frame()
                return
            now = time.monotonic()
            if now - self._last >= 0.2:
                self._latest = frame
                self._last = now
                self.frame = None
                self.serial += 1

    def _expire_frame(self):
        if self._latest is not None and time.monotonic() - self._last > 5:
            self._clear_frame()

    def read_frame(self):
        """Convert on demand, once per sample, even when multiple viewers poll."""
        with self._encode:
            with self.lock:
                self._expire_frame()
                if self.frame is not None or self._latest is None:
                    return self.frame
                frame = self._latest
            scale = min(1.0, 780 / frame.width, 440 / frame.height)
            try:
                image = frame.reformat(
                    width=max(1, round(frame.width * scale)),
                    height=max(1, round(frame.height * scale)),
                    format="rgb24",
                ).to_image()
                buf = io.BytesIO()
                image.save(buf, "JPEG", quality=85)
            except (av.error.FFmpegError, OSError, ValueError):
                return None
            with self.lock:
                self._expire_frame()
                if self._latest is frame and self.mode == "start" and not self.stop.is_set():
                    self.frame = buf.getvalue()
                    return self.frame
                return None

    def status(self):
        with self.lock:
            self._expire_frame()
            return {
                "mode": self.mode,
                "note": self.note,
                "error": self.error,
                "frame": self.serial if self.frame or self._latest is not None else 0,
                "ready": self.ready,
                "journal": self.journal,
                "secret": bool(self.secret),
                "hasPassword": self.has_password,
                "standby": self.mode == "start" and self.note.startswith("待机"),
                "scheduled": bool(
                    self.mode == "start" and self.plan and self.plan["mode"] in ("solar", "fixed")
                ),
                "saved": self.file.is_file(),
            }

    def report(self, text):
        with self.lock:
            if not self.stop.is_set():
                self.note = text

    def _show(self, image, stats):
        now = time.monotonic()
        if now - self._last < 0.2:
            return
        buf = io.BytesIO()
        image.convert("RGB").save(buf, "JPEG", quality=86)
        with self.lock:
            if self.stop.is_set():
                return
            self.frame = buf.getvalue()
            self.serial += 1
            self._last = now
            self.note = "连接成功 · " + stats

    def _work(self, mode, camera, threshold):
        message = None
        failed = False
        try:
            if mode == "models":
                install(self.lib.models)
                self.ready = all(verified(self.lib.models / n) for n in MANIFEST)
                if not self.ready:
                    raise ValueError()
                message = "模型已校验，可以开始监测。"
            elif mode == "start":

                def capture(gate):
                    try:
                        monitor(
                            camera, self.lib, gate, self.report, threshold, on_frame=self._observe
                        )
                    finally:
                        self._observe(None)

                if self.plan and self.plan["mode"] in ("solar", "fixed"):
                    schedule.run_schedule(self.plan, self.stop, self.report, capture)
                else:
                    capture(self.stop)
            else:
                preview(camera, self.stop, self._show, snapshot=mode == "test")
                if not self.frame and not self.stop.is_set():
                    failed = True
                    message = "摄像头没有返回视频画面，请检查取流路径。"
        except av.error.HTTPUnauthorizedError:
            failed = True
            message = "认证失败，请检查摄像头的 RTSP 账号和密码。"
        except Exception as exc:  # noqa: BLE001 - never forward library errors containing RTSP URLs
            failed = True
            if mode == "models":
                message = "模型安装失败，请检查网络，或按说明离线放置模型。"
            elif str(exc) == "空间不足":
                message = "剩余空间不足 2 GiB，请先释放空间。"
            else:
                message = "无法取流，请检查摄像头地址、端口和路径，确认已开启 RTSP。"
        finally:
            with self.lock:
                if self.stop.is_set() and not failed:
                    message = "已停止，正在录制的片段已收尾。"
                if mode != "test" or failed or self.stop.is_set():
                    self._clear_frame()
                if message:
                    self.note = message
                self.error = failed
                self.mode = "idle"

    def command(self, action, msg, *, restoring=False):
        with self.lock:
            if self.quit.is_set():
                raise InputError("服务正在退出。")
            if action == "stop":
                if self.mode == "models":
                    raise InputError("模型安装中，请稍候。")
                self.stop.set()
                self._clear_frame()
                if self.mode != "idle":
                    self.note = "正在停止并保存，请稍候…"
                    self.mode = "stopping"
                else:
                    self.note = "已停止。"
                    self.error = False
                return
            if self.mode != "idle":
                raise InputError("请先停止当前任务。")
            if action == "forget_password":
                raw = self._raw()
                if raw:
                    raw.pop("sealed", None)
                    raw.pop("password", None)
                    raw.update(remember=False, autostart=False)
                    atomic(self.file, json.dumps(raw, ensure_ascii=False))
                self.has_password = False
                self._clear_frame()
                self.note = "已清除保存的密码和启动后自动监测选项。"
                self.error = False
                return
            if action == "forget":
                self.has_password = False
                self.file.unlink(missing_ok=True)
                self._clear_frame()
                self.note = "已清除本机保存的连接设置。"
                self.error = False
                return
            camera = level = None
            if action in ("save", "test", "preview", "start"):
                camera, level = parse(msg)
                raw = self._raw()
                if type(msg.get("remember", False)) is not bool:
                    raise InputError("记住密码选项无效。")
                plan = None
                if action in ("save", "start") and "schedule" in msg:
                    try:
                        plan = schedule.validate(msg["schedule"])
                    except ValueError as exc:
                        raise InputError(str(exc)) from None
                    level = msg.get("level", 65) if plan["mode"] == "light" else None
                if action == "start" and not self.ready:
                    raise InputError("请先安装检测模型。")
                if action == "save":
                    self._save(camera, level, plan, msg, raw)
                    return
                if not camera.password and (msg.get("remember", True) or self.secret):
                    source = raw if msg.get("remember", True) else {**raw, "sealed": None}
                    resolved = self._connect_password(camera, source)
                else:
                    resolved = camera
                if action == "start":
                    if not restoring and (msg.get("remember") or msg.get("autostart")):
                        self._save(camera, level, plan, msg, raw)
                    self.plan = plan
                camera = resolved
            elif action != "models":
                raise InputError("未知操作。")
            self.stop.clear()
            self._clear_frame()
            self.error = False
            self.mode = action
            self.note = "下载并校验模型中…" if action == "models" else "正在连接摄像头…"
            self.task = threading.Thread(
                target=self._work, args=(action, camera, level), name="camera"
            )
            self.task.start()

    def signal_close(self):
        with self.lock:
            self.quit.set()
            self.stop.set()

    def close(self):
        self.signal_close()
        if self.task:
            self.task.join()
        self.watcher.join()
        with self.lock:
            self._clear_frame()
