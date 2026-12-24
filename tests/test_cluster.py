"""分布式形态的验收用例：网关 + 两个 Issue 实例 + 独立 worker。

验证的是「拆开之后还成立」的性质，而不是接口返回值：
1. 未登录也能拿到会话信息，登录后请求经网关分发到两个实例；
2. 绕过网关直连实例、伪造签名、拿别的路径的签名重放，都会被拒；
3. 两个实例共用同一个库，会话、幂等键、乐观锁都跨实例生效；
4. Web 只写消息，worker 单独进程投递，两边数据一致；
5. 某个实例不可用时网关自动切走，全部不可用才返回 502。
"""

import socket
import threading
import time

import pytest
import requests
from waitress.server import create_server

from backend import handoff
from backend.app import create_app
from backend.config import internal_key, session_key
from backend.gateway import create_gateway
from backend.outbox import dispatch
from backend.storage import connect


def free_port():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


def serve(app):
    """在后台线程里起一个真端口，模拟独立部署的实例进程。"""
    port = free_port()
    server = create_server(app, host="127.0.0.1", port=port, threads=4)
    threading.Thread(target=server.run, daemon=True).start()
    base = "http://127.0.0.1:%d" % port
    for _ in range(80):
        try:
            requests.get(base + "/healthz", timeout=0.5)
            return server, base
        except requests.RequestException:
            time.sleep(0.05)
    raise RuntimeError("实例未能在预期时间内启动")


@pytest.fixture(scope="module")
def cluster(tmp_path_factory):
    database = tmp_path_factory.mktemp("cluster") / "cluster.db"
    secret = session_key(database)
    create_app(database, secret=secret, service=True, name="bootstrap")
    servers = [serve(create_app(database, secret=secret, service=True, name=name))
               for name in ("issue:1", "issue:2")]
    bases = [base for _, base in servers]
    yield dict(
        db=database,
        bases=bases,
        servers=servers,
        secret=secret,
        gateway=create_gateway(database, bases, secret=secret),
    )
    for server, _ in servers:
        server.close()


def login(client, name="yurong"):
    res = client.post(
        "/api/login",
        headers={"X-TraceKit": "1"},
        json={"login": name, "password": "trace123"},
    )
    assert res.status_code == 200, res.json
    return client


def signed(cluster, uid, role, path, *, now=None):
    body, sign = handoff.encode(cluster["secret"], uid, role, path, now=now)
    return {handoff.ACTOR: body, handoff.SIGN: sign}


def test_gateway_login_then_proxy(cluster):
    client = cluster["gateway"].test_client()
    anonymous = client.get("/api/session")
    assert anonymous.status_code == 200 and anonymous.json["user"] is None
    for name, password in (("a" * 41, "trace123"), ("yurong", "x" * 129), ("yurong", "  ")):
        response = client.post("/api/login", headers={"X-TraceKit": "1"},
                               json={"login": name, "password": password})
        assert response.status_code == 400
    assert client.post("/api/login", headers={"X-TraceKit": "1"},
                       json={"login": "yurong", "password": "x" * 128}).status_code == 401
    login(client)
    session = client.get("/api/session").json
    assert session["user"]["name"] == "余容" and session["projects"]
    res = client.post(
        "/api/projects/1/issues",
        headers={"X-TraceKit": "1"},
        json={"title": "经网关转发的建单"},
    )
    assert res.status_code == 201
    assert res.headers["X-Served-By"] in cluster["bases"]


def test_direct_call_without_gateway_is_rejected(cluster):
    base = cluster["bases"][0]
    read = requests.get(base + "/api/projects/1/issues", timeout=5)
    write = requests.post(
        base + "/api/projects/1/issues",
        headers={"X-TraceKit": "1"},
        json={"title": "绕过网关"},
        timeout=5,
    )
    assert read.status_code == 401 and write.status_code == 401
    # 登录接口也只允许网关提供
    assert (
        requests.post(
            base + "/api/login",
            headers={"X-TraceKit": "1"},
            json={"login": "yurong", "password": "trace123"},
            timeout=5,
        ).status_code
        == 405
    )


def test_forged_or_replayed_signature_is_rejected(cluster):
    base = cluster["bases"][0]
    good = signed(cluster, 2, "普通用户", "/api/projects/1/issues")
    forged = dict(good, **{handoff.SIGN: "0" * 64})
    assert (
        requests.get(
            base + "/api/projects/1/issues",
            headers=dict(forged, **{"X-TraceKit": "1"}),
            timeout=5,
        ).status_code
        == 401
    )
    # 用 A 路径签的头去打 B 路径不算数
    wrong_path = signed(cluster, 2, "普通用户", "/api/session")
    assert (
        requests.get(
            base + "/api/projects/1/issues",
            headers=dict(wrong_path, **{"X-TraceKit": "1"}),
            timeout=5,
        ).status_code
        == 401
    )
    # 过期签名同样无效
    stale = signed(cluster, 2, "普通用户", "/api/projects/1/issues", now=time.time() - 120)
    assert (
        requests.get(
            base + "/api/projects/1/issues",
            headers=dict(stale, **{"X-TraceKit": "1"}),
            timeout=5,
        ).status_code
        == 401
    )
    assert internal_key(cluster["db"])  # 密钥落在库旁边，重启后仍一致


def test_session_works_on_every_instance(cluster):
    client = login(cluster["gateway"].test_client())
    served = set()
    for _ in range(4):
        res = client.get("/api/projects/1/issues")
        assert res.status_code == 200
        served.add(res.headers["X-Served-By"])
    # 两个实例都在处理同一个 cookie 会话
    assert served == set(cluster["bases"])


def test_idempotency_key_spans_instances(cluster):
    client = login(cluster["gateway"].test_client())
    headers = {"X-TraceKit": "1", "Idempotency-Key": "cluster-once-1"}
    first = client.post("/api/projects/1/issues", headers=headers, json={"title": "跨实例幂等"})
    second = client.post("/api/projects/1/issues", headers=headers, json={"title": "跨实例幂等"})
    assert first.status_code == second.status_code == 201
    assert first.json["id"] == second.json["id"]
    assert second.headers.get("Idempotent-Replay") == "1"
    assert first.headers["X-Served-By"] != second.headers["X-Served-By"]
    db = connect(cluster["db"])
    try:
        count = db.execute(
            "SELECT COUNT(*) AS n FROM issues WHERE title='跨实例幂等'"
        ).fetchone()["n"]
    finally:
        db.close()
    assert count == 1


def test_optimistic_lock_spans_instances(cluster):
    client = login(cluster["gateway"].test_client(), "admin")
    issue = client.post(
        "/api/projects/1/issues", headers={"X-TraceKit": "1"}, json={"title": "跨实例乐观锁"}
    ).json["id"]
    body = dict(
        action="分诊", version=1, owner=2, kind="缺陷", module="前端界面", priority="P2"
    )
    first = client.post("/api/issues/%d" % issue, headers={"X-TraceKit": "1"}, json=body)
    second = client.post("/api/issues/%d" % issue, headers={"X-TraceKit": "1"}, json=body)
    assert first.status_code == 200 and second.status_code == 409
    # 两次确实落在不同实例上，冲突是库级版本号挡住的，不是进程内状态
    assert first.headers["X-Served-By"] != second.headers["X-Served-By"]


def test_worker_and_web_are_separate(cluster):
    client = login(cluster["gateway"].test_client(), "admin")
    client.post(
        "/api/projects/1/issues",
        headers={"X-TraceKit": "1"},
        json={"title": "留给 worker 投递"},
    )
    before = client.get("/api/projects/1/outbox").json
    assert before["stats"]["pending"] >= 1
    db = connect(cluster["db"])  # 独立连接，等价于另一个 worker 进程
    try:
        result = dispatch(db, lambda row: None, 500)
    finally:
        db.close()
    assert result["sent"] >= 1 and result["dead"] == 0
    after = client.get("/api/projects/1/outbox").json
    assert after["stats"]["pending"] == 0


def test_health_reports_all_instances(cluster):
    res = cluster["gateway"].test_client().get("/healthz")
    assert res.status_code == 200 and res.json["ok"] is True
    urls = {row["url"] for row in res.json["instances"]}
    assert urls == set(cluster["bases"])


def test_gateway_fails_over_and_reports_502(cluster):
    dead = "http://127.0.0.1:%d" % free_port()
    degraded = create_gateway(cluster["db"], [dead], secret=cluster["secret"])
    client = login(degraded.test_client())
    res = client.get("/api/projects/1/issues")
    assert res.status_code == 502
    assert res.json["trace"] and res.json["instances"]
    # 网关自身仍然健康，只是下游全部不可用
    assert client.get("/healthz").status_code == 503


def test_gateway_retry_policy(cluster, monkeypatch):
    from backend import gateway

    client = login(cluster["gateway"].test_client())
    original = gateway.internal_request
    attempts = []

    def lost_reply(method, url, **kwargs):
        attempts.append(url)
        if len(attempts) == 1:
            raise requests.ReadTimeout("reply lost")
        return original(method, url, **kwargs)

    monkeypatch.setattr(gateway, "internal_request", lost_reply)
    headers = {"X-TraceKit": "1"}
    path = "/api/projects/1/issues"
    data = {"title": "连接中断后重试"}
    assert client.post(path, headers=headers, json=data).status_code == 502
    assert len(attempts) == 1
    attempts.clear()
    assert client.get(path).status_code == 200
    assert len(attempts) == 2
    attempts.clear()
    headers["Idempotency-Key"] = "retry-after-timeout"
    assert client.post(path, headers=headers, json=data).status_code == 201
    assert len(attempts) == 2
    attempts.clear()
    assert client.post("/api/projects/1/versions", headers=headers, json={}).status_code == 502
    assert len(attempts) == 1
