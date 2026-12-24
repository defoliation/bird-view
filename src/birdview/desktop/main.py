"""Windows desktop controls. All network activity starts with an explicit user action."""

import queue
import threading
import tkinter as tk
import webbrowser
from tkinter import ttk

import av
from PIL import Image, ImageTk

from birdview.camera.preview import preview
from birdview.camera.rtsp import Camera, monitor
from birdview.core.models import model_file
from birdview.journal.watch import run
from birdview.web.server import JournalServer


def launch(library):
    root = tk.Tk()
    root.title("窗台来客 · BirdView")
    frame = ttk.Frame(root, padding=18)
    frame.grid(sticky="nsew")
    ttk.Label(frame, text="窗台来客", font=("Microsoft YaHei", 16, "bold")).grid(
        row=0, column=0, columnspan=6, sticky="w"
    )

    def entry(row, col, label, default="", size=18, secret=False):
        ttk.Label(frame, text=label).grid(row=row, column=col, sticky="w", pady=6)
        field = ttk.Entry(frame, width=size, show="*" if secret else "")
        field.grid(row=row, column=col + 1, sticky="w", padx=6)
        field.insert(0, default)
        return field

    host = entry(1, 0, "摄像头地址")
    port = entry(1, 2, "端口", "554", 7)
    path = entry(1, 4, "取流路径", "/stream1")
    user = entry(2, 0, "设备账号")
    password = entry(2, 2, "密码", secret=True)
    threshold = entry(2, 4, "开启亮度", "65", 7)
    auto = tk.BooleanVar(value=True)
    ttk.Checkbutton(frame, text="按光线启停", variable=auto).grid(
        row=3, column=0, columnspan=2, sticky="w"
    )
    ttk.Label(frame, text="不保存账号与密码 · 仅录视频 · 默认不共享").grid(
        row=3, column=2, columnspan=4, sticky="w"
    )
    actions = ttk.Frame(frame)
    actions.grid(row=4, column=0, columnspan=6, sticky="w", pady=10)
    image = ttk.Label(frame)
    image.grid(row=5, column=0, columnspan=6)
    status = tk.StringVar(value="填写摄像头信息后可先获取一帧。")
    journal = tk.StringVar(value="本地档案")
    for i, state in enumerate((status, journal), 6):
        ttk.Label(frame, textvariable=state, wraplength=650).grid(
            row=i, column=0, columnspan=6, sticky="w", pady=4
        )
    stop = threading.Event()
    shutdown = threading.Event()
    events = queue.SimpleQueue()
    latest = queue.Queue(maxsize=1)
    worker = watcher = None
    servers = {}
    closing = False

    def show(pic, stats):
        try:
            latest.get_nowait()
        except queue.Empty:
            pass
        latest.put_nowait((pic, stats))

    def task(camera, mode, level):
        try:
            if mode == "monitor":
                monitor(camera, library, stop, lambda text: events.put((status, text)), level)
            else:
                preview(camera, stop, show, snapshot=mode == "snapshot")
            if mode != "snapshot":
                events.put((status, "已停止"))
        except av.error.HTTPUnauthorizedError:
            events.put((status, "认证失败，请核对摄像头账号和密码"))
        except Exception as exc:  # noqa: BLE001 - keep private diagnostics inside the operation boundary
            msg = (
                "剩余空间不足 2 GiB"
                if str(exc) == "空间不足"
                else "操作中止，请检查设备及模型 · " + type(exc).__name__
            )
            events.put((status, msg))

    def start(mode):
        nonlocal worker, watcher
        if closing:
            return
        if worker and worker.is_alive():
            status.set("请先停止当前预览或监测")
            return
        try:
            camera = Camera(
                host.get().strip(), user.get(), password.get(), int(port.get()), path.get().strip()
            )
            camera.uri()
            level = int(threshold.get()) if auto.get() and mode == "monitor" else None
            if level is not None and not 9 <= level <= 255:
                raise ValueError()
            if mode == "monitor":
                for name in ("bird.onnx", "dinov2-small.onnx"):
                    model_file(library.models, name)
        except ValueError:
            status.set("请填写设备地址、端口、取流路径，并检查亮度值为 9 至 255")
            return
        except FileNotFoundError:
            status.set("缺少模型或校验失败，请执行 birdview models")
            return
        password.delete(0, "end")
        stop.clear()
        image.config(image="")
        image.image = None
        status.set("正在连接")
        if mode == "monitor" and not (watcher and watcher.is_alive()):
            watcher = threading.Thread(
                target=run,
                args=(library,),
                kwargs={
                    "watch": True,
                    "stop": shutdown,
                    "report": lambda text: events.put((journal, text)),
                },
            )
            watcher.start()
        worker = threading.Thread(target=task, args=(camera, mode, level))
        worker.start()

    def stop_server(which):
        srv = servers.pop(which, None)
        if srv:
            srv.shutdown()
            srv.server_close()

    def open_web():
        if closing:
            return
        if not (library.journal / "来访记录.html").exists():
            run(library, report=journal.set)
        if "local" not in servers:
            server = JournalServer(library)
            servers["local"] = server
            threading.Thread(target=server.serve_forever, daemon=True).start()
        webbrowser.open(servers["local"].url)

    def share():
        if not closing:
            share_journal(root, library, servers, stop_server)

    def close():
        nonlocal closing
        closing = True
        stop.set()
        for name in list(servers):
            stop_server(name)
        status.set("正在结束录像与后台任务…")

    def poll():
        while not events.empty():
            state, text = events.get()
            state.set(text)
        try:
            pic, stats = latest.get_nowait()
            image.image = ImageTk.PhotoImage(pic)
            image.config(image=image.image)
            status.set(stats)
        except queue.Empty:
            pass
        if closing and not (worker and worker.is_alive()):
            shutdown.set()
            if not watcher or not watcher.is_alive():
                root.destroy()
                return
        root.after(60, poll)

    for label, action in (
        ("获取一帧", lambda: start("snapshot")),
        ("实时预览", lambda: start("preview")),
        ("开始监测", lambda: start("monitor")),
        ("停止并保存", stop.set),
        ("本地档案", open_web),
        ("录像目录", lambda: webbrowser.open(library.recordings.as_uri())),
        ("手机共享", share),
    ):
        ttk.Button(actions, text=label, command=action).pack(side="left", padx=3)
    root.report_callback_exception = lambda kind, exc, trace: status.set(
        "操作失败 · " + kind.__name__
    )
    root.protocol("WM_DELETE_WINDOW", close)
    poll()
    root.mainloop()


def share_journal(root, library, servers, stop_server):
    import cv2

    dialog = tk.Toplevel(root)
    dialog.title("局域网共享")
    ttk.Label(dialog, text="仅限可信家庭网络。HTTP 未加密，关闭本窗口停止共享。").pack(
        padx=12, pady=8
    )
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
            if not (library.journal / "来访记录.html").is_file():
                label.config(text="请先生成鸟类档案")
                return
            srv = JournalServer(library, host, originals=originals.get())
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
        except Exception:  # noqa: BLE001 - keep private diagnostics inside the operation boundary
            stop_server("lan")
            label.config(text="无法共享，请核对本机局域网地址")

    button = ttk.Button(dialog, text="开启本次共享", command=enable)
    button.pack(pady=5)
    label.pack(padx=12, pady=6)
    dialog.protocol("WM_DELETE_WINDOW", lambda: (stop_server("lan"), dialog.destroy()))
    dialog.transient(root)
    dialog.grab_set()
