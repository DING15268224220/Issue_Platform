"""Check the local demo through Nginx. Writes only with --write."""
import argparse
import time
import uuid

import requests

parser = argparse.ArgumentParser()
parser.add_argument("--port", type=int, default=18090)
parser.add_argument("--write", action="store_true", help="Create a test project, issue and comment")
args = parser.parse_args()
base = f"http://127.0.0.1:{args.port}/api"
session = requests.Session()
session.trust_env = False
session.headers.update({"X-TraceKit": "1"})


def call(path, data=None, expected=200, key=None):
    headers = {"Idempotency-Key": key} if key else {}
    method = "GET" if data is None else "POST"
    r = session.request(method, base + path, json=data, headers=headers, timeout=8)
    assert r.status_code == expected, (path, r.status_code, r.text[:200])
    return r


def login(name):
    call("/login", dict(login=name, password="trace123"))


health = session.get(base.removesuffix("/api") + "/healthz", timeout=8).json()
assert health["ok"] and health["mode"] == "cluster"
assert not {"database", "issues", "outbox"}.intersection(health)
login("admin")
nodes = set()
for _ in range(6):
    r = call("/session")
    assert r.json()["user"]["role"] == "平台管理者"
    nodes.add(r.headers["X-Served-By"])
assert nodes == {"web1", "web2"}, nodes
print("Shared session:", sorted(nodes))
for _ in range(2):
    assert len(call("/projects/1/issues").json()) >= 82
state = call("/cluster").json()
print("Cluster:", state)
assert all(n["online"] for n in state["web"] + state["workers"])
assert state["redis"]["hits"] and state["storage"]
if args.write:
    tag = uuid.uuid4().hex[:8]
    pid = call("/projects", dict(name="分布式验收 " + tag), 201).json()["id"]
    path = f"/projects/{pid}/issues"
    assert not call(path).json()
    data = dict(title="导出 CSV 文件时中文乱码", body="Windows 下打开报表时，中文字段显示异常。")
    first = call(path, data, 201, tag)
    second = call(path, data, 201, tag)
    assert second.headers["Idempotent-Replay"] == "1" and first.json() == second.json()
    issue = first.json()["id"]
    assert [r["id"] for r in call(path).json()] == [issue]
    edit = dict(action="评论", note="请检查导出文件的 UTF-8 编码。", version=1)
    assert call(f"/issues/{issue}", edit).json()["version"] == 2
    call(f"/issues/{issue}", edit, 409)
    assert call(path).json()[0]["id"] == issue
    for _ in range(20):
        queue = call("/cluster").json()["queue"]
        if queue["sent"] >= state["queue"]["sent"] + 2:
            break
        time.sleep(0.5)
    assert queue["sent"] >= state["queue"]["sent"] + 2 and queue["dead"] == 0, queue
    print("Replay, optimistic lock, cache invalidation, delivery OK", pid, issue, queue)
login("yurong")
call("/cluster", expected=403)
if args.write:
    assert not call(path).json()
    call(f"/issues/{issue}", expected=404)
print("Access control OK")
