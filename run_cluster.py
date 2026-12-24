"""一条命令起一套本地最小分布式：1 个网关 + N 个 Issue 实例 + 1 个 outbox worker。

    python run_cluster.py                 # 网关 5080，实例 5081 / 5082
    python run_cluster.py --issues 3      # 再扩一个实例
    python run_cluster.py --port 6080 --base 6081

三个角色是三个独立进程，共用同一个 SQLite 文件（WAL 模式）。可以单独 kill 掉某个实例，
网关会自动跳过它；重启该实例后它又能接着分担请求，因为实例本身不保存会话。
"""

import argparse
import os
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable


def spawn(argv):
    print("+", " ".join(argv), flush=True)
    return subprocess.Popen(argv, cwd=str(ROOT))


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

    from backend.storage import initialize  # 先建库，避免多个实例同时初始化

    initialize(args.database, True)

    bases = ["http://127.0.0.1:%d" % (args.base + n) for n in range(args.issues)]
    children = []
    for n, _ in enumerate(bases):
        children.append(
            spawn(
                [
                    PY,
                    "run.py",
                    "--issue",
                    "--database",
                    args.database,
                    "--port",
                    str(args.base + n),
                ]
            )
        )
    time.sleep(1.5)  # 等实例开始监听，再让网关接客
    children.append(
        spawn(
            [
                PY,
                "run.py",
                "--gateway",
                "--database",
                args.database,
                "--upstream",
                ",".join(bases),
                "--port",
                str(args.port),
            ]
        )
    )
    children.append(
        spawn([PY, "run.py", "--dispatch", "--database", args.database])
    )

    url = "http://127.0.0.1:%d" % args.port
    print("cluster ready:", url, "|", ", ".join(bases), flush=True)
    if args.open:
        webbrowser.open(url)

    try:
        while children:
            for child in list(children):
                code = child.poll()
                if code is not None:
                    print("child exited:", child.args, code, flush=True)
                    children.remove(child)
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


if __name__ == "__main__":
    main()
