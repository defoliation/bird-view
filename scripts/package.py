"""Build isolated, versioned release candidates. Never publish or replace an existing target."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
import check_public
import media_sources

ROOT = Path(__file__).resolve().parents[1]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"]["version"]
IMAGE = f"birdview:{VERSION}-amd64"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare(out):
    out = out.resolve()
    if out == ROOT or ROOT in out.parents:
        raise ValueError("Output must be outside the source tree")
    if not re.fullmatch(r"\d+\.\d+\.\d+", VERSION):
        raise ValueError("Expected a three-part numeric version")
    if out.exists():
        raise FileExistsError("Choose a new output folder for this target")
    if check_public.check() or ((ROOT / ".git").exists() and check_public.check(staged=True)):
        raise ValueError("Source inventory or privacy check failed")


def run(*args, env=None, cwd=ROOT):
    subprocess.run(args, cwd=cwd, env=env, check=True)


def python_packages(destination, env):
    run(sys.executable, "-B", "-m", "build", "--no-isolation", "--outdir", destination, env=env)
    source = destination / f"BirdView-Source-{VERSION}.zip"
    with zipfile.ZipFile(source, "x") as archive:
        for name in sorted(check_public.REQUIRED):
            entry = zipfile.ZipInfo("bird-view/" + name)
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, (ROOT / name).read_bytes())
    outputs = list(destination.iterdir())
    if (
        len(outputs) != 3
        or not any(p.suffix == ".whl" for p in outputs)
        or not any(p.name.endswith(".tar.gz") for p in outputs)
    ):
        raise ValueError("Expected source ZIP, sdist and wheel")
    for path in outputs:
        if check_public.check(path):
            raise ValueError("Package check failed")
    wheel = next(p for p in outputs if p.suffix == ".whl")
    testdir = Path(env["BIRDVIEW_HOME"]).parent / "installed-wheel"
    run(
        sys.executable,
        "-B",
        "-m",
        "pip",
        "install",
        "--no-index",
        "--no-deps",
        "--no-compile",
        "--target",
        testdir,
        wheel,
        env=env,
    )
    run(
        sys.executable,
        "-B",
        "-c",
        "from birdview.web.console import ASSETS,ROOT; from birdview.web.template import render_template; "
        "assert all((ROOT/p).is_file() for p,_ in ASSETS.values()); assert '<script>' in render_template()",
        cwd=testdir,
        env={**env, "PYTHONPATH": str(testdir)},
    )


def weights(tmp, folder):
    from birdview.core.models import MANIFEST, install, model_file

    output = tmp / "weights"
    output.mkdir()
    if folder:
        for name in MANIFEST:
            shutil.copyfile(model_file(folder, name), output / name)
    else:
        install(output)
    for name in MANIFEST:
        model_file(output, name)
    return output


def notices(folder, target):
    record = json.loads((folder / "inventory.json").read_text("utf8"))
    with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for name, expected in record["sha256"].items():
            path = (folder / name).resolve()
            if folder.resolve() not in path.parents or digest(path) != expected:
                raise ValueError("Notice inventory mismatch")
            z.write(path, name)
        z.write(folder / "inventory.json", "inventory.json")


def windows(args, tmp, out, env):
    if sys.platform != "win32":
        raise RuntimeError("Windows packaging requires Windows x64")
    output = tmp / "windows"
    model_dir = weights(tmp, args.model_dir)
    run(
        "pwsh",
        "-NoProfile",
        "-File",
        ROOT / "packaging/windows/build.ps1",
        "-Python",
        sys.executable,
        "-MakeNSIS",
        args.nsis,
        "-OutputDir",
        output,
        "-ModelDir",
        model_dir,
        env=env,
    )
    setup = output / f"BirdView-Setup-{VERSION}-x64.exe"
    with setup.open("rb") as binary:
        magic = binary.read(2)
    if magic != b"MZ" or digest(setup) != Path(str(setup) + ".sha256").read_text().split()[0]:
        raise ValueError("Installer validation failed")
    notices(
        output / "intermediate/dist/BirdView/_internal/licenses",
        out / f"BirdView-Windows-Licenses-{VERSION}.zip",
    )
    shutil.copyfile(setup, out / setup.name)


def docker_context(tmp, model_dir, wheelhouse):
    context = tmp / "context"
    context.mkdir()
    for name in sorted(check_public.REQUIRED):
        if name.startswith(("src/birdview/", "licenses/")) or name in {
            "LICENSE",
            "THIRD_PARTY_NOTICES.md",
            "scripts/collect_licenses.py",
            "scripts/media-sources.json",
            "requirements-tested.txt",
        }:
            p = context / name
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, p)
    shutil.copytree(model_dir, context / "weights")
    recipe = (ROOT / "Dockerfile").read_text("utf8")
    if wheelhouse:
        wheels = context / "wheels"
        wheels.mkdir()
        for path in wheelhouse.glob("*.whl"):
            if path.is_symlink() or not path.is_file():
                raise ValueError("Expected regular wheels")
            shutil.copyfile(path, wheels / path.name)
        if not list(wheels.iterdir()):
            raise ValueError("Empty wheelhouse")
        base = "FROM ${PYTHON_IMAGE}"
        pip = "RUN python -m pip install --no-cache-dir --only-binary=:all: -r requirements-tested.txt && python -m pip check"
        if recipe.count(base) != 1 or recipe.count(pip) != 1:
            raise ValueError("Update the offline recipe to match Dockerfile")
        recipe = recipe.replace(
            base,
            base
            + """ AS dependencies
ENV ORT_DISABLE_TELEMETRY=1
COPY wheels /wheels
COPY requirements-tested.txt ./
RUN python -m pip install --no-index --no-cache-dir --only-binary=:all: --find-links /wheels -r requirements-tested.txt
"""
            + base,
        )
        recipe = recipe.replace(
            pip,
            "COPY --from=dependencies /usr/local/lib/python3.12/site-packages/ /usr/local/lib/python3.12/site-packages/\nRUN python -m pip check",
        )
    with (context / "Dockerfile").open("x", encoding="utf8", newline="\n") as f:
        f.write(
            recipe
            + "\nCOPY weights/ /opt/birdview-models/\nENV BIRDVIEW_WEIGHTS=/opt/birdview-models\n"
        )
    return context


def wslc_tags(raw):
    """WSLC may emit a JSON array or one JSON object per line."""
    data = raw.decode("utf-8-sig").strip()
    if data.startswith("["):
        rows = json.loads(data)
    else:
        rows = [json.loads(line) for line in data.splitlines() if line.strip()]
    return [x["Repository"] + ":" + x["Tag"] for x in rows]


def docker(args, tmp, out, env):
    engine = [args.engine]
    if args.session:
        if args.engine != "wslc":
            raise ValueError("--session applies to wslc only")
        engine.extend(["--session", args.session])
    compose = (ROOT / "compose.offline.yaml").read_text("utf8")
    if f"image: {IMAGE}\n" not in compose or "pull_policy: never" not in compose:
        raise ValueError("Offline Compose version mismatch")
    if args.engine == "docker":
        tags = subprocess.check_output(
            [*engine, "image", "ls", "--format", "{{.Repository}}:{{.Tag}}"], text=True
        ).splitlines()
    else:
        tags = wslc_tags(subprocess.check_output([*engine, "images", "--format", "json"]))
    if any(tag == IMAGE or tag.endswith("/" + IMAGE) for tag in tags):
        raise FileExistsError("Use a clean builder. The release tag already exists.")
    context = docker_context(tmp, weights(tmp, args.model_dir), args.wheelhouse)
    platform = ["--platform", "linux/amd64"] if args.engine == "docker" else []
    run(
        *engine,
        "build",
        *platform,
        "--build-arg",
        f"PYTHON_IMAGE={args.base_image}",
        "-t",
        IMAGE,
        context,
        env=env,
    )
    smoke = """import os,json,hashlib,platform,urllib.request
from pathlib import Path
from birdview.core.paths import Library
from birdview.web.console import running
from birdview.detection.detector import Detector
from birdview.recognition.appearance import encoder
assert platform.machine()=='x86_64' and os.environ['ORT_DISABLE_TELEMETRY']=='1'
lib=Library.current().ensure()
Detector(lib.models)
encoder(lib.models)
with running(lib,container=True,bind='127.0.0.1') as server:
    assert server.controller.ready
    assert b'console.js' in urllib.request.urlopen(server.url,timeout=4).read()
folder=Path('/opt/birdview-licenses')
inventory=json.loads((folder/'inventory.json').read_text())['sha256']
assert inventory and all(hashlib.sha256((folder/n).read_bytes()).hexdigest()==h for n,h in inventory.items())
"""
    run(
        *engine,
        "run",
        "--rm",
        "--network",
        "none",
        "--pull",
        "never",
        "--cpus",
        "2",
        "--memory",
        "2g",
        "--entrypoint",
        "python",
        IMAGE,
        "-c",
        smoke,
        env=env,
    )
    run(*engine, "save", "-o", out / f"BirdView-Docker-{VERSION}-linux-amd64.tar", IMAGE, env=env)
    shutil.copyfile(ROOT / "compose.offline.yaml", out / "compose.yaml")


def package(args):
    output = args.output.resolve()
    prepare(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    sys.path.insert(0, str(ROOT / "src"))
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".birdview-build-") as name:
        tmp = Path(name)
        out = tmp / "deliver"
        out.mkdir()
        env = {
            **os.environ,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONPATH": str(ROOT / "src"),
            "BIRDVIEW_HOME": str(tmp / "library"),
        }
        for key in ("BIRDVIEW_WEIGHTS", "BIRDVIEW_CAMERA_PASSWORD_FILE", "BIRDVIEW_ORIGIN"):
            env.pop(key, None)
        if args.target == "python":
            python_packages(out, env)
        elif args.target == "media":
            media_sources.build(out / f"BirdView-Media-Sources-{VERSION}.zip", args.media_cache)
        elif args.target == "windows":
            windows(args, tmp, out, env)
        else:
            docker(args, tmp, out, env)
        for n in ["LICENSE", "THIRD_PARTY_NOTICES.md", "CHANGELOG.md", "SECURITY.md"]:
            shutil.copyfile(ROOT / n, out / n)
        (out / "deployment.md").write_text(
            (ROOT / "docs/deployment.md")
            .read_text("utf8")
            .replace("../SECURITY.md", "SECURITY.md"),
            encoding="utf8",
        )
        shutil.copyfile(ROOT / "docs/library.md", out / "library.md")
        files = sorted(out.iterdir())
        with (out / "SHA256SUMS.txt").open("x", encoding="utf8", newline="\n") as stream:
            for p in files:
                stream.write(f"{digest(p)}  {p.name}\n")
        if output.exists():
            raise FileExistsError("Output folder changed during build")
        out.rename(output)
        print("Created", args.target, "candidate", VERSION)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=("python", "media", "windows", "docker"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model-dir", type=Path, help="Use verified local models")
    parser.add_argument("--nsis", default="makensis.exe")
    parser.add_argument("--media-cache", type=Path)
    parser.add_argument("--engine", choices=("docker", "wslc"), default="docker")
    parser.add_argument("--session")
    parser.add_argument("--wheelhouse", type=Path, help="Local Linux amd64 CPython 3.12 wheels")
    parser.add_argument("--base-image", default="python:3.12-slim-bookworm")
    package(parser.parse_args())


if __name__ == "__main__":
    main()
