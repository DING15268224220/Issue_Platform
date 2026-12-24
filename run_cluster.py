"""一条命令起一套本地最小分布式：1 个网关 + N 个 Issue 实例 + 1 个 outbox worker。

    python run_cluster.py                 # 网关 5080，实例 5081 / 5082
    python run_cluster.py --issues 3      # 再扩一个实例
    python run_cluster.py --port 6080 --base 6081

三个角色分别运行在独立进程中，共用同一个 SQLite 文件（WAL 模式）。可以单独 kill 掉某个实例，
网关会自动跳过它；重启该实例后它又能接着分担请求，因为实例本身不保存会话。
"""

import argparse
import os
import subprocess
import sys
import time
import webbrowser

import requests
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable


def spawn(argv):
    print("+", " ".join(argv), flush=True)
    return subprocess.Popen(argv, cwd=str(ROOT))


def wait_ready(url, children, timeout=30):
    deadline = time.monotonic() + timeout
    with requests.Session() as client:
        client.trust_env = False
        while time.monotonic() < deadline:
            if any(child.poll() is not None for child in children):
                raise SystemExit("启动进程异常退出，请检查端口占用及上方错误信息。")
            try:
                response = client.get(url + "/healthz", timeout=2)
                if response.ok and response.json().get("ok"):
                    return
            except (requests.RequestException, ValueError):
                pass
            time.sleep(0.2)
    raise SystemExit(f"等待 {url} 超时，请检查实例端口和数据库路径。")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=5080, help="网关端口")
    parser.add_argument("--base", type=int, default=5081, help="第一个实例端口")
    parser.add_argument("--issues", type=int, default=2, help="Issue 实例数量")
    parser.add_argument(
        "--database",
        default=os.environ.get(
            "TRACEKIT_DATABASE", str(ROOT / "data" / "demo-v3.db")
        ),
        help="三个角色共用的数据库文件",
    )
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()

    if args.issues < 1:
        parser.error("至少需要一个 Issue 实例")

    if not (1 <= args.port <= 65535 and 1 <= args.base <= 65536 - args.issues):
        parser.error("端口须在 1–65535 之间")
    if args.base <= args.port < args.base + args.issues:
        parser.error("网关端口不能与实例端口重叠")

    from backend import config
    from backend.storage import initialize

    # Resolve once before starting children with a different working directory.
    database = str(Path(args.database).resolve())
    initialize(database, True)
    config.session_key(database)
    config.internal_key(database)
    bases = ["http://127.0.0.1:%d" % (args.base + n) for n in range(args.issues)]
    url = "http://127.0.0.1:%d" % args.port
    children = []
    command = [PY, "run.py", "--database", database]
    try:
        for n in range(args.issues):
            children.append(spawn(command + ["--issue", "--port", str(args.base + n)]))
        children.append(spawn(command + ["--gateway", "--upstream", ",".join(bases),
                                         "--port", str(args.port)]))
        children.append(spawn(command + ["--dispatch"]))
        wait_ready(url, children)
        print("cluster ready:", url, "|", ", ".join(bases), flush=True)
        if args.open:
            webbrowser.open(url)

        while children:
            for child in list(children):
                code = child.poll()
                if code is not None:
                    print("child exited:", child.args, code, flush=True)
                    children.remove(child)
                    if "--gateway" in child.args:
                        raise SystemExit("网关进程已退出")
            time.sleep(2)
    except KeyboardInterrupt:
        print("stopping cluster", flush=True)
    finally:
        for child in children:
            child.terminate()
        for child in children:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    main()
