"""Assemble redistributable notices from the exact build environment, offline."""

import argparse
import hashlib
import json
import re
import sys
from importlib.metadata import distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = (
    "av",
    "opencv-python-headless",
    "pillow",
    "numpy",
    "onnxruntime",
    "protobuf",
    "flatbuffers",
    "packaging",
    "astral",
    "tzdata",
) + (() if sys.platform == "win32" else ("cryptography", "cffi", "pycparser"))
PATTERN = re.compile(
    r"^(license|copying|copyright|authors|thirdpartynotices|notice|privacy\.md)", re.IGNORECASE
)


def put(target, relative, src):
    path = target / relative
    if not src.is_file() or not src.stat().st_size:
        raise RuntimeError(f"Missing notice for {relative}")
    if target not in path.resolve().parents:
        raise ValueError("Unexpected license path")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(src.read_bytes())


def include_package(target, name):
    dist = distribution(name)
    folder = f"{name}-{dist.version}"
    count = 0
    for source in dist.files or ():
        if not PATTERN.match(source.name):
            continue
        if not any(part.endswith(".dist-info") for part in source.parts) and source.parts[
            0
        ] not in {"cv2", "onnxruntime"}:
            continue
        if ".." in source.parts:
            raise ValueError("Unexpected metadata path")
        put(target, Path(folder) / str(source), Path(dist.locate_file(source)))
        count += 1
    if not count:
        raise RuntimeError("No license files for " + name)
    if (
        name == "onnxruntime"
        and not (target / folder / "onnxruntime/ThirdPartyNotices.txt").is_file()
    ):
        raise RuntimeError("ONNX Runtime notices missing")
    return dist.version


def assemble(target, nsis):
    target = target.resolve()
    if target.exists() and any(target.iterdir()):
        raise ValueError("Use an empty license output directory")
    versions = {name: include_package(target, name) for name in PACKAGES}
    base = Path(sys.base_prefix)
    versions["Python"] = ".".join(map(str, sys.version_info[:3]))
    if sys.platform == "win32":
        if not nsis:
            raise ValueError("NSIS license is required")
        put(target, "NSIS/COPYING", nsis)
        versions["pyinstaller"] = include_package(target, "pyinstaller")
        put(target, "Python/LICENSE.txt", base / "LICENSE.txt")
        for component in ("tcl", "tk"):
            notices = list((base / "tcl").glob(component + "[0-9]*/license.terms"))
            if not notices and component == "tcl":
                notices = list((base / "tcl").glob("license.terms"))
            if not notices and component == "tcl":
                import tkinter

                revision = tkinter.Tcl().eval("info patchlevel")
                notices = [ROOT / "licenses" / f"Tcl-{revision}.txt"]
            if not notices:
                raise RuntimeError("Missing " + component + " license")
            put(target, component + "/license.terms", notices[0])
    else:
        v = sys.version_info
        put(target, "Python/LICENSE.txt", base / f"lib/python{v.major}.{v.minor}/LICENSE.txt")
    for path in sorted((ROOT / "licenses").glob("*.txt")):
        put(target, path.name, path)
    put(target, "models.json", ROOT / "src/birdview/core/models.json")
    put(target, "media-sources.json", ROOT / "scripts/media-sources.json")
    put(target, "BirdView/LICENSE", ROOT / "LICENSE")
    put(target, "BirdView/THIRD_PARTY_NOTICES.md", ROOT / "THIRD_PARTY_NOTICES.md")
    index = {
        "versions": versions,
        "sha256": {
            p.relative_to(target).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(target.rglob("*"))
            if p.is_file()
        },
    }
    (target / "inventory.json").write_text(
        json.dumps(index, indent=2, sort_keys=True) + "\n", encoding="utf8"
    )
    print("Verified notices:", len(index["sha256"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target", type=Path)
    parser.add_argument("--nsis", type=Path, help="Path to the NSIS COPYING file")
    opts = parser.parse_args()
    assemble(opts.target, opts.nsis)
