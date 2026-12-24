"""Select an isolated user library. Never infer a library from the checkout."""

import os
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Library:
    root: Path
    shared_models: Path | None = None

    @classmethod
    def current(cls):
        override = os.environ.get("BIRDVIEW_HOME")
        default = (
            Path(
                os.getenv("LOCALAPPDATA")
                or os.getenv("XDG_DATA_HOME")
                or Path.home() / ".local" / "share"
            )
            / "BirdView"
        )
        root = Path(override).expanduser() if override else default
        if not root.is_absolute():
            raise ValueError("BIRDVIEW_HOME 必须是独立目录的绝对路径")
        return cls(root.resolve())

    @property
    def state(self):
        return self.root / "state"

    @property
    def models(self):
        if self.shared_models is not None:
            return self.shared_models
        if getattr(sys, "frozen", False):
            return Path(sys._MEIPASS) / "weights"
        if os.getenv("BIRDVIEW_WEIGHTS"):
            folder = Path(os.environ["BIRDVIEW_WEIGHTS"])
            if not folder.is_absolute():
                raise ValueError("模型路径应为绝对路径")
            return folder.resolve()
        return self.root / "models"

    @property
    def recordings(self):
        return self.root / "recordings"

    @property
    def journal(self):
        return self.root / "journal"

    @property
    def settings(self):
        return self.root / "settings"

    @property
    def cache(self):
        return self.state / "cache"

    def ensure(self):
        root = self.root
        if (root / ".birdview-library").is_symlink():
            raise ValueError("目录标记不能是链接")
        if (
            not root.is_absolute()
            or root.parent == root
            or root == Path.home()
            or (root / "pyproject.toml").exists()
            or (root / ".git").exists()
        ):
            raise ValueError("请选择独立的空目录作为数据目录")
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        marker = root / ".birdview-library"
        if not marker.exists():
            if any(root.iterdir()):
                raise ValueError("拒绝接管已有文件的目录，请指定一个空目录")
            with marker.open("x", encoding="ascii") as stream:
                stream.write("birdview-v1")
        if marker.read_text("ascii") != "birdview-v1":
            raise ValueError("无法识别数据目录版本")
        for path in (
            self.state,
            self.root / "models",
            self.recordings,
            self.journal,
            self.settings,
            self.cache,
        ):
            if path.resolve() != path:
                raise ValueError("数据子目录不可重定向")
            path.mkdir(mode=0o700, exist_ok=True)
        return self
