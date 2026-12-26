"""Build the stream URL in memory only. Keep credentials out of logs and error messages."""

import ipaddress
import re
from dataclasses import dataclass, field
from urllib.parse import quote

import av

from birdview.detection.detector import Detector
from birdview.detection.light import Light
from birdview.recording.recorder import run


@dataclass(frozen=True, repr=False)
class Camera:
    host: str
    user: str
    password: str = field(repr=False)
    port: int = 554
    path: str = "/stream1"

    def uri(self):
        try:
            ip = ipaddress.ip_address(self.host)
            host = f"[{ip}]" if ip.version == 6 else str(ip)
        except ValueError:
            if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", self.host):
                raise ValueError("请输入摄像头 IP 或主机名，不要粘贴完整地址") from None
            host = self.host
        if (
            not 1 <= self.port <= 65535
            or not self.path.startswith("/")
            or self.path.startswith("//")
        ):
            raise ValueError("请核对端口和取流路径")
        if any(ch.isspace() or ch in "@#\\" for ch in self.path):
            raise ValueError("取流路径不能包含账号、密码或空格")
        login = ""
        if self.user or self.password:
            login = quote(self.user, safe="") + ":" + quote(self.password, safe="") + "@"
        return f"rtsp://{login}{host}:{self.port}{self.path}"


def connect(uri):
    av.logging.set_level(av.logging.PANIC)
    return av.open(
        uri, options={"rtsp_transport": "tcp", "allowed_media_types": "video"}, timeout=(7, 8)
    )


def monitor(camera, library, stop, report, threshold=65, *, on_frame=None):
    av.logging.set_level(av.logging.PANIC)
    uri = camera.uri()
    model = Detector(library.models)
    light = Light(threshold, report) if threshold is not None else None
    while not stop.is_set():
        try:
            if light and not light.active:
                light.wait(uri, stop)
                if not light.active or stop.is_set():
                    continue
            report("正在连接摄像头")
            with connect(uri) as src:
                run(src, model, library.recordings, stop, report, light, on_frame=on_frame)
            if light and not light.active:
                continue
        except av.error.HTTPUnauthorizedError:
            raise
        except (
            av.error.InvalidDataError,
            av.error.TimeoutError,
            av.error.EOFError,
            av.error.ExitError,
            ConnectionError,
            EOFError,
        ):
            pass
        finally:
            # No stale camera image during reconnection, light standby or shutdown.
            if on_frame is not None:
                on_frame(None)
        if not stop.is_set():
            report("连接中断，10 秒后重试")
            stop.wait(10)
