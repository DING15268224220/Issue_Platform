import argparse
import getpass
import os
import subprocess
import threading
import time
import webbrowser
from pathlib import Path

from waitress import serve
from werkzeug.security import generate_password_hash

from backend import config, cluster
from backend.app import create_app
from backend.gateway import create_gateway
from backend.outbox import default_handler, dispatch
from backend.roles import ROLES
from backend.storage import connect, initialize

ROOT = Path(__file__).resolve().parent


def database(path, demo):
    """没显式指定时沿用 V3 的库位置，老用户升级后数据不搬家。

    容器或编排部署时可用 TRACEKIT_DATABASE 环境变量覆盖库路径，避免把库写进镜像层。
    """
    if path:
        return str(Path(path))
    env_path = os.environ.get("TRACEKIT_DATABASE", "").strip()
    if env_path:
        return str(Path(env_path))
    (ROOT / "data").mkdir(exist_ok=True)
    return str(ROOT / "data" / ("demo-v3.db" if demo else "team.db"))


def launch(url, desktop):
    for exe in [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    ]:
        if desktop and Path(exe).is_file():
            subprocess.Popen([exe, "--app=" + url])
            return
    webbrowser.open(url)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--team", action="store_true")
    parser.add_argument("--add", nargs=3, metavar=("LOGIN", "NAME", "ROLE"))
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--desktop", action="store_true")
    parser.add_argument("--port", type=int, default=5090)
    parser.add_argument("--dispatch", action="store_true")
    parser.add_argument("--max-attempts", type=int, default=5)
    parser.add_argument("--issue", action="store_true", help="以无状态 Issue 实例启动")
    parser.add_argument("--gateway", action="store_true", help="以 API 网关启动")
    parser.add_argument("--upstream", default="", help="网关下游实例，逗号分隔")
    parser.add_argument("--database", default=None, help="指定数据库文件")
    args = parser.parse_args()

    demo = not (args.team or args.add)
    path = "postgresql" if cluster.enabled() else database(args.database, demo)

    if args.issue:
        app = create_app(
            path, demo=demo, service=True, name="issue:%d" % args.port,
            secret=os.environ.get("TRACEKIT_SECRET_KEY") or config.session_key(path),
        )
        print("issue", app.config["DATABASE"], flush=True)
        serve(app, host="127.0.0.1", port=args.port, threads=6)
    elif args.gateway:
        bases = [x.strip() for x in args.upstream.split(",") if x.strip()] or (
            config.instances(path)
        )
        if not cluster.enabled() and not Path(path).exists():
            initialize(path, demo)
        app = create_gateway(path, bases, demo=demo)
        print("gateway", path, "->", bases, flush=True)
        serve(app, host="127.0.0.1", port=args.port, threads=8)
    elif args.dispatch:
        # 独立 worker：与 Web 进程分离，可同时跑多个实例，重复消息由 consumed 表去重。
        if not cluster.enabled() and not Path(path).exists():
            initialize(path, demo)
        print("outbox worker", path, flush=True)
        worker = connect(path)
        try:
            while True:
                result = dispatch(
                    worker, default_handler, 50, max_attempts=args.max_attempts
                )
                if result["sent"] or result["failed"] or result["dead"]:
                    print(result, flush=True)
                if cluster.enabled():
                    with worker:
                        cluster.heartbeat(worker)
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            worker.close()
    elif args.add:
        login, name, role = args.add
        if role not in ROLES or not all(0 < len(x.strip()) <= 40 for x in args.add):
            parser.error("请检查用户名、姓名，身份须为普通用户或平台管理者")
        password = getpass.getpass("Password (10-128): ").strip()
        if not 10 <= len(password) <= 128:
            parser.error("密码长度有误")
        create_app(path, demo=demo)  # 确保库与初始账号已就绪
        with connect(path) as db:
            db.execute(
                "INSERT INTO users(login,name,role,password) VALUES(?,?,?,?)",
                (login.strip(), name.strip(), role, generate_password_hash(password)),
            )
        print("账号已创建")
    else:
        app = create_app(path, demo=demo, name=os.environ.get("NODE_NAME", "issue"))
        url = f"http://127.0.0.1:{args.port}"
        if args.open or args.desktop:
            threading.Timer(1, launch, args=(url, args.desktop)).start()
        print(url, flush=True)
        serve(app, host="0.0.0.0" if cluster.enabled() else os.environ.get("TRACEKIT_HOST", "127.0.0.1"), port=args.port, threads=6)
