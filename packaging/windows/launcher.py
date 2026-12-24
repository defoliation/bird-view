"""Start the local browser console. The small desktop window owns its lifetime."""

import argparse
import os
import sys
from tkinter import messagebox

# Apply before imports in both normal Python and frozen entry points.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"

from birdview.core.paths import Library
from birdview.desktop.main import launch


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    launch(Library.current().ensure(), port=args.port, no_browser=args.no_browser)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 - do not display local paths or credentials
        if "--no-browser" not in sys.argv:
            messagebox.showerror(
                "窗台来客", "无法启动，请检查是否已运行、数据目录可用且端口未占用。"
            )
        sys.exit(1)
