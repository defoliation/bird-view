"""Run the local CI checks with synthetic inputs and a private temporary library."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    import importlib.util

    if not shutil.which("git") or not importlib.util.find_spec("yaml"):
        raise SystemExit("Install Git and requirements-dev.txt for the mandatory checks.")
    if not shutil.which("node"):
        raise SystemExit("Install Node.js for the mandatory gallery checks.")
    with tempfile.TemporaryDirectory(prefix="birdview-ci-") as tmp:
        env = {
            **os.environ,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUTF8": "1",
            "ORT_DISABLE_TELEMETRY": "1",
            "BIRDVIEW_HOME": str(Path(tmp) / "library"),
            "BIRDVIEW_KEY_DIR": str(Path(tmp) / "keys"),
            "PYTHONPATH": str(ROOT / "src"),
        }
        for key in ("BIRDVIEW_WEIGHTS", "BIRDVIEW_CAMERA_PASSWORD_FILE", "BIRDVIEW_ORIGIN"):
            env.pop(key, None)

        def run(*args):
            print("+", *args, flush=True)
            subprocess.run([sys.executable, "-B", *args], env=env, cwd=ROOT, check=True)

        run("scripts/check_public.py")
        if (ROOT / ".git").exists():
            run("scripts/check_public.py", "--staged")
        paths = ["src", "scripts", "tests", "packaging"]
        run("-m", "ruff", "check", "--no-cache", *paths)
        run("-m", "ruff", "format", "--no-cache", "--check", *paths)
        run("-m", "pip", "check")
        # The gallery is tested after its data placeholders have been populated.
        subprocess.run(
            ["node", "--check", "src/birdview/web/static/console.js"], cwd=ROOT, env=env, check=True
        )
        run("-m", "unittest", "discover", "-s", "tests", "-v")


if __name__ == "__main__":
    main()
