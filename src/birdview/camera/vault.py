"""Protect RTSP device passwords. No plaintext fallbacks or web-readable credentials."""

import base64
import ctypes
import json
import os
import stat
import sys
from ctypes import wintypes
from pathlib import Path


class VaultError(ValueError):
    pass


def _dpapi(data, protect):
    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("ptr", ctypes.c_void_p)]

    buf = ctypes.create_string_buffer(data)
    raw = Blob(len(data), ctypes.addressof(buf))
    result = Blob()
    dll = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    fn = dll.CryptProtectData if protect else dll.CryptUnprotectData
    fn.argtypes = [
        ctypes.POINTER(Blob),
        ctypes.c_void_p,
        ctypes.POINTER(Blob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(Blob),
    ]
    fn.restype = wintypes.BOOL
    # CRYPTPROTECT_UI_FORBIDDEN, current user's context only.
    if not fn(ctypes.byref(raw), None, None, None, None, 1, ctypes.byref(result)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.ptr, result.size)
    finally:
        ctypes.memset(result.ptr, 0, result.size)
        kernel.LocalFree(result.ptr)


def _cipher(create, library_root):
    from cryptography.fernet import Fernet

    folder = Path(os.environ.get("BIRDVIEW_KEY_DIR") or Path.home() / ".config" / "birdview-keys")
    if (
        not folder.is_absolute()
        or folder.resolve() != folder
        or folder.is_relative_to(library_root)
    ):
        raise VaultError("密钥目录需独立于资料库。")
    if create:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = folder / "device.key"

    def private(path):
        info = path.stat()
        if sys.platform != "win32" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise VaultError("请检查密钥文件及目录的归属和访问权限。")

    private(folder)
    if create and not key.exists():
        try:
            fd = os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "wb") as stream:
                stream.write(Fernet.generate_key())
                stream.flush()
                os.fsync(stream.fileno())
    if key.is_symlink() or not stat.S_ISREG(key.stat().st_mode):
        raise VaultError("密钥文件不可用。")
    private(key)
    return Fernet(key.read_bytes())


def _scope(camera, device_id):
    return [device_id, camera.host, camera.port, camera.path, camera.user]


def seal(camera, device_id, root):
    if not camera.password:
        raise VaultError("请先填写设备密码。")
    payload = json.dumps([_scope(camera, device_id), camera.password]).encode()
    try:
        if sys.platform == "win32":
            return "dpapi:" + base64.b64encode(_dpapi(payload, True)).decode("ascii")
        return "fernet:" + _cipher(True, root).encrypt(payload).decode("ascii")
    except VaultError:
        raise
    except Exception:  # noqa: BLE001 - do not forward provider diagnostics
        raise VaultError("设备密码加密失败，请检查系统凭据服务或密钥目录权限。") from None


def unseal(value, camera, device_id, root):
    try:
        kind, token = value.split(":", 1)
        if kind == "dpapi" and sys.platform == "win32":
            payload = _dpapi(base64.b64decode(token, validate=True), False)
        elif kind == "fernet" and sys.platform != "win32":
            payload = _cipher(False, root).decrypt(token.encode("ascii"))
        else:
            raise ValueError()
        scope, password = json.loads(payload)
        if scope != _scope(camera, device_id) or not isinstance(password, str) or not password:
            raise ValueError()
        return password
    except Exception:  # noqa: BLE001 - never return credentials or platform error text
        raise VaultError("无法解密此设备的密码，请核对连接信息或重新输入后保存。") from None
