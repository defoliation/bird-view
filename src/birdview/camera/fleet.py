"""Persistent camera identities. The original library remains the primary camera."""

import json
import re
import secrets
from threading import RLock

from birdview.camera.controller import Controller, InputError
from birdview.core.paths import Library
from birdview.core.storage import atomic, optional


def valid_name(value):
    if (
        not isinstance(value, str)
        or not 1 <= len(value.strip()) <= 32
        or any(ord(c) < 32 for c in value)
        or "://" in value
        or "@" in value
    ):
        raise InputError("请输入 1 至 32 个字符的摄像头名称，不要填写连接地址。")
    return value.strip()


def child_library(parent, key):
    if not re.fullmatch(r"c[a-f0-9]{12}", key):
        raise InputError("摄像头编号无效。")
    folder = parent.root / "cameras" / key
    if folder.resolve() != folder:
        raise InputError("摄像头资料库路径无效。")
    return Library(folder, shared_models=parent.models).ensure()


class Fleet:
    def __init__(self, lib, secret=None):
        self.lib = lib
        self.file = lib.settings / "cameras.json"
        self.lock = RLock()
        self.devices = {}
        self.info = optional(self.file) or {"main": {"name": "摄像头 1", "archived": False}}
        if "main" not in self.info or self.info["main"]["archived"]:
            raise InputError("缺少主摄像头。")
        try:
            self.devices["main"] = Controller(lib, secret=secret)
            for key, item in self.info.items():
                valid_name(item["name"])
                if key != "main" and not item["archived"]:
                    self.devices[key] = self._new(key)
        except BaseException:
            self.close()
            raise

    def _new(self, key):
        return Controller(child_library(self.lib, key), model_owner=self.devices["main"])

    def _persist(self, key, name, archived=False):
        name = valid_name(name)
        if any(
            item["name"].casefold() == name.casefold() for k, item in self.info.items() if k != key
        ):
            raise InputError("名称已被使用，请换一个。")
        updated = {**self.info, key: {"name": name, "archived": archived}}
        atomic(self.file, json.dumps(updated, ensure_ascii=False))
        self.info = updated

    def get(self, key):
        with self.lock:
            if not isinstance(key, str) or key not in self.devices:
                raise InputError("摄像头不存在或已移除。")
            return self.devices[key]

    def listing(self):
        with self.lock:
            rows = []
            for key, meta in self.info.items():
                item = {"id": key, "name": meta["name"], "archived": meta["archived"]}
                if key in self.devices:
                    status = self.devices[key].status()
                    item.update(
                        mode=status["mode"],
                        error=status["error"],
                        saved=status["saved"],
                        standby=status["standby"],
                        recording=status["note"].startswith("录像中"),
                    )
                rows.append(item)
            return rows

    def change(self, action, key, name):
        with self.lock:
            if action in ("add", "restore"):
                if action == "add":
                    key = "c" + secrets.token_hex(6)
                    if key in self.info:
                        raise InputError("请重试。")
                    name = valid_name(name)
                    if any(m["name"].casefold() == name.casefold() for m in self.info.values()):
                        raise InputError("名称已被使用，请换一个。")
                else:
                    if not isinstance(key, str) or not self.info.get(key, {}).get("archived"):
                        raise InputError("未找到移除的设备。")
                    name = self.info[key]["name"]
                ctrl = self._new(key)
                try:
                    self._persist(key, name)
                except BaseException:
                    ctrl.close()
                    raise
                self.devices[key] = ctrl
            elif action == "rename":
                self.get(key)
                self._persist(key, name)
            elif action == "remove":
                ctrl = self.get(key)
                if key == "main":
                    raise InputError("主摄像头请使用清除已存设置。")
                if ctrl.status()["mode"] != "idle":
                    raise InputError("请先停止该摄像头。")
                self._persist(key, self.info[key]["name"], True)
                self.devices.pop(key)
                ctrl.close()
                key = "main"
            else:
                raise InputError("未知操作。")
            return key

    def command(self, key, action, msg):
        with self.lock:
            ctrl = self.get(key)
            if action == "models" and ctrl.model_owner and ctrl.model_owner.mode != "idle":
                raise InputError("主摄像头正在使用，暂时无法安装共享模型。")
            if action == "models":
                ctrl = self.devices["main"]
            ctrl.command(action, msg)
            return self.get(key).status()

    def signal_close(self):
        with self.lock:
            for ctrl in self.devices.values():
                ctrl.signal_close()

    def close(self):
        self.signal_close()
        for ctrl in self.devices.values():
            ctrl.close()
