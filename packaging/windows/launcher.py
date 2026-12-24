"""Start the local browser console. The small desktop window owns its lifetime."""

import argparse
import os
import sys
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk

# Apply before imports in both normal Python and frozen entry points.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"

from birdview.core.paths import Library
from birdview.desktop.main import share_journal
from birdview.web.console import running


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    root = tk.Tk()
    root.withdraw()
    root.title("窗台来客 · BirdView")
    root.resizable(False, False)
    root.configure(background="#f5f7f1")
    if getattr(sys, "frozen", False):
        root.iconbitmap(str(Path(sys._MEIPASS) / "birdview.ico"))
    library = Library.current().ensure()
    with running(library, port=args.port) as server:
        children = {}
        closing = False

        def stop_server(key):
            child = children.pop(key, None)
            if child:
                child.shutdown()
                child.server_close()

        def share():
            if not closing:
                share_journal(root, library, children, stop_server)

        def open_panel():
            webbrowser.open(server.url)

        def close():
            nonlocal closing
            if closing:
                return
            closing = True
            for key in list(children):
                stop_server(key)
            server.controller.stop.set()
            note.set("正在结束后台任务，请稍候…")
            root.after(50, root.quit)

        def update():
            if not closing:
                note.set(server.controller.status()["note"])
                root.after(800, update)

        def label(text, **kwargs):
            tk.Label(root, text=text, bg="#f5f7f1", fg="#185a49", **kwargs).pack(
                padx=24, anchor="w", pady=4
            )

        label("窗台来客", font=("Microsoft YaHei", 18, "bold"))
        note = tk.StringVar()
        label("", textvariable=note, wraplength=405, font=("Microsoft YaHei", 10))
        buttons = ttk.Frame(root)
        buttons.pack(padx=24, pady=14)
        for text, cmd in (
            ("打开控制台", open_panel),
            ("录像目录", lambda: os.startfile(library.recordings)),
            ("手机共享", share),
            ("退出", close),
        ):
            ttk.Button(buttons, text=text, command=cmd).pack(side="left")
        label("最小化可继续监测。关闭此窗口将结束监测和共享。", font=("Microsoft YaHei", 9))
        label(server.url, font=("Segoe UI", 10))
        root.protocol("WM_DELETE_WINDOW", close)
        update()
        if not args.no_browser:
            root.deiconify()
            root.after(250, open_panel)
        else:
            # Used for isolated local installation checks.
            if os.environ.get("BIRDVIEW_TEST_EXIT"):

                def finish_check():
                    if Path(os.environ["BIRDVIEW_TEST_EXIT"]).is_file():
                        close()
                    else:
                        root.after(300, finish_check)

                root.after(300, finish_check)
        root.mainloop()
        root.destroy()


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 - do not display local paths or credentials
        if "--no-browser" not in sys.argv:
            messagebox.showerror(
                "窗台来客", "无法启动，请检查是否已运行、数据目录可用且端口未占用。"
            )
        sys.exit(1)
