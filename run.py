import argparse
import getpass
import subprocess
import threading
import time
import webbrowser
from pathlib import Path
from werkzeug.security import generate_password_hash
from waitress import serve
from backend.app import create_app
from backend.outbox import default_handler, dispatch
from backend.storage import connect
from backend.roles import ROLES

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--team", action="store_true")
    parser.add_argument("--add", nargs=3, metavar=("LOGIN", "NAME", "ROLE"))
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--desktop", action="store_true")
    parser.add_argument("--port", type=int, default=5090)
    parser.add_argument("--dispatch", action="store_true")
    parser.add_argument("--max-attempts", type=int, default=5)
    args = parser.parse_args()
    app = create_app(demo=not (args.team or args.add))
    if args.dispatch:
        # 独立 worker：与 Web 进程分离，可同时跑多个实例，重复消息由 consumed 表去重。
        print("outbox worker", app.config["DATABASE"], flush=True)
        worker = connect(app.config["DATABASE"])
        try:
            while True:
                result = dispatch(
                    worker, default_handler, 50, max_attempts=args.max_attempts
                )
                if result["sent"] or result["failed"] or result["dead"]:
                    print(result, flush=True)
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
        with connect(app.config["DATABASE"]) as db:
            db.execute(
                "INSERT INTO users(login,name,role,password) VALUES(?,?,?,?)",
                (login.strip(), name.strip(), role, generate_password_hash(password)),
            )
        print("账号已创建")
    else:
        url = f"http://127.0.0.1:{args.port}"

        def launch():
            for path in [
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            ]:
                if args.desktop and Path(path).is_file():
                    subprocess.Popen([path, "--app=" + url])
                    return
            webbrowser.open(url)

        if args.open or args.desktop:
            threading.Timer(1, launch).start()
        print(url, flush=True)
        serve(app, host="127.0.0.1", port=args.port, threads=6)
