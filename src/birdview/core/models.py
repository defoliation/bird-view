"""Only the explicit models command can download weights."""

import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

MANIFEST = json.loads(Path(__file__).with_suffix(".json").read_text("utf8"))


def verified(path):
    info = MANIFEST[path.name]
    if not path.is_file() or path.stat().st_size != info["size"]:
        return False
    with path.open("rb") as model:
        return hashlib.file_digest(model, "sha256").hexdigest() == info["sha256"]


def model_file(folder, name):
    path = folder / name
    if not verified(path):
        raise FileNotFoundError("请先运行 birdview models 安装或校验模型 " + name)
    return path


def install(folder):
    for name, info in MANIFEST.items():
        dest = folder / name
        if verified(dest):
            continue
        if dest.exists():
            raise ValueError(name + " 已存在但校验不符，请先自行备份并移出")
        tmp = None
        try:
            with (
                urlopen(info["url"], timeout=45) as response,
                NamedTemporaryFile(dir=folder, delete=False) as f,
            ):
                tmp = Path(f.name)
                digest = hashlib.sha256()
                while chunk := response.read(1024 * 1024):
                    if f.tell() + len(chunk) > info["size"]:
                        raise ValueError("模型文件过大")
                    digest.update(chunk)
                    f.write(chunk)
                if digest.hexdigest() != info["sha256"] or f.tell() != info["size"]:
                    raise ValueError("模型文件校验失败")
            # Same-directory exclusive publication, including FAT volumes on Windows.
            if os.name == "nt":
                tmp.rename(dest)
            else:
                dest.hardlink_to(tmp)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
