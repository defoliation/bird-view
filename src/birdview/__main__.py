"""BirdView command line. Local privacy defaults are set before inference."""

import argparse
import sys

from birdview.core.paths import Library


def arguments(args):
    parser = argparse.ArgumentParser(prog="birdview", description="窗台来客 · 本地观鸟与录像")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("desktop", help="打开桌面程序")
    commands.add_parser("init", help="创建独立空数据目录并显示路径")
    models = commands.add_parser("models", help="下载公开模型并校验")
    models.add_argument("--check", action="store_true", help="只做离线校验")
    for name, help_text in [("scan", "为本地录像建档"), ("filter", "复检原始录像并输出 CSV")]:
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument("--watch", action="store_true", help="持续扫描至手动停止")
    console = commands.add_parser("console", help="摄像头配置与监测控制台")
    console.add_argument("--container", action="store_true", help="容器模式，启用管理员验证")
    console.add_argument("--port", type=int, default=8787)
    server = commands.add_parser("serve", help="按需启动档案网页，默认仅本机")
    server.add_argument("--host", default="127.0.0.1", help="指定本机私有 IPv4 才会开启局域网共享")
    server.add_argument("--port", type=int, default=0)
    server.add_argument(
        "--allow-originals", action="store_true", help="允许局域网用户下载未删除的原片"
    )
    cloud = commands.add_parser("identify", help="可选云端识种，会外发鸟类裁图并可能消耗额度")
    cloud.add_argument(
        "--send-crops",
        action="store_true",
        required=True,
        help="同意本次向外部服务发送待鉴定档案的裁图",
    )
    return parser.parse_args(args)


def dispatch(args):
    lib = Library.current().ensure()
    if args.command == "init":
        print(lib.root)
    elif args.command == "models":
        from birdview.core.models import MANIFEST, install, model_file

        if not args.check:
            install(lib.models)
        for name in MANIFEST:
            model_file(lib.models, name)
            print(name, "校验通过")
    elif args.command == "filter":
        from birdview.recording.filter import run

        print("已复检", run(lib, args.watch))
    elif args.command == "scan":
        from birdview.journal.watch import run

        return run(lib, watch=args.watch)
    elif args.command == "console":
        from birdview.web.console import serve

        serve(lib, args.container, args.port)
    elif args.command == "serve":
        from birdview.journal.watch import run
        from birdview.web.server import JournalServer

        if not (lib.journal / "来访记录.html").exists() and run(lib):
            return 1
        with JournalServer(lib, args.host, args.port, originals=args.allow_originals) as server:
            if server.shared:
                if not sys.stdout or not sys.stdout.isatty():
                    raise RuntimeError("请从交互终端启动共享")
                print(
                    "HTTP 未加密，仅限可信家庭网络。账号 bird，访问密码",
                    server.password,
                    "管理码",
                    server.code,
                )
            print(server.url, flush=True)
            server.serve_forever()
    elif args.command == "identify":
        from birdview.journal.watch import run as scan
        from birdview.species.worker import run

        if scan(lib):
            return 1
        if run(lib, consent=args.send_crops):
            return 1
        return scan(lib)
    else:
        from birdview.desktop.main import launch

        launch(lib)
    return 0


def main(args=None):
    options = arguments(args)
    try:
        return dispatch(options)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001 - keep private diagnostics inside the operation boundary
        message = "无法完成操作 · " + type(exc).__name__ + "。请检查独立数据目录、模型文件和依赖。"
        if not sys.stderr:
            from tkinter import messagebox

            messagebox.showerror("窗台来客", message)
        else:
            print(message, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
