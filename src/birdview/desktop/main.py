"""Desktop launcher for the multi-camera browser console."""

import os
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import ttk

from PIL import Image, ImageTk

from birdview.web.console import running
from birdview.web.server import JournalServer


def launch(library, *, port=0, no_browser=False):
    root = tk.Tk()
    root.withdraw()
    root.title("窗台来客 · BirdView")
    root.resizable(False, False)
    root.configure(background="#f5f7f1")
    if getattr(sys, "frozen", False):
        root.iconbitmap(str(Path(sys._MEIPASS) / "birdview.ico"))
    with running(library, port=port) as server:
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
            server.fleet.signal_close()
            note.set("正在结束后台任务，请稍候…")
            root.after(50, root.quit)

        def update():
            if not closing:
                rows = server.fleet.listing()
                monitored = sum(r.get("mode") == "start" for r in rows)
                note.set(
                    server.controller.status()["note"]
                    if len(rows) == 1
                    else f"正在监测 {monitored} 台摄像头"
                )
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
        if not no_browser:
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


def share_journal(root, library, servers, stop_server):
    import cv2

    dialog = tk.Toplevel(root)
    dialog.title("局域网共享")
    ttk.Label(dialog, text="仅限可信家庭网络。HTTP 未加密，关闭本窗口停止共享。").pack(
        padx=12, pady=8
    )
    from birdview.camera.fleet import child_library
    from birdview.core.storage import optional

    registry = optional(library.settings / "cameras.json") or {"main": {"name": "摄像头 1"}}
    choices = {item["name"]: key for key, item in registry.items() if not item.get("archived")}
    ttk.Label(dialog, text="仅共享所选摄像头的档案").pack()
    selected = ttk.Combobox(dialog, values=list(choices), state="readonly", width=30)
    selected.current(0)
    selected.pack(pady=5)
    field = ttk.Entry(dialog, width=30)
    field.pack()
    ttk.Label(dialog, text="填写本机的局域网 IPv4 地址").pack()
    originals = tk.BooleanVar(value=False)
    share_files = ttk.Checkbutton(dialog, text="允许下载原片", variable=originals)
    share_files.pack()
    label = ttk.Label(dialog)

    def enable():
        try:
            host = field.get().strip()
            from birdview.web.server import allowed_host

            if allowed_host(host).is_loopback:
                raise ValueError()
            key = choices[selected.get()]
            target = library if key == "main" else child_library(library, key)
            if not (target.journal / "来访记录.html").is_file():
                label.config(text="请先生成鸟类档案")
                return
            srv = JournalServer(target, host, originals=originals.get())
            servers["lan"] = srv
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            grid = cv2.QRCodeEncoder_create().encode(srv.url)
            grid = cv2.copyMakeBorder(grid, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=255)
            code = ImageTk.PhotoImage(
                Image.fromarray(cv2.resize(grid, None, fx=6, fy=6, interpolation=cv2.INTER_NEAREST))
            )
            label.config(
                image=code,
                compound="top",
                text=f"{srv.url}\n账号 bird    访问密码 {srv.password}\n管理码 {srv.code}",
            )
            label.image = code
            button.config(state="disabled")
            field.config(state="disabled")
            share_files.config(state="disabled")
            selected.config(state="disabled")
        except Exception:  # noqa: BLE001 - keep private diagnostics inside the operation boundary
            stop_server("lan")
            label.config(text="无法共享，请核对本机局域网地址")

    button = ttk.Button(dialog, text="开启本次共享", command=enable)
    button.pack(pady=5)
    label.pack(padx=12, pady=6)
    dialog.protocol("WM_DELETE_WINDOW", lambda: (stop_server("lan"), dialog.destroy()))
    dialog.transient(root)
    dialog.grab_set()
