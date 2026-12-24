"""幂等接口与可靠投递的用例。

两类分布式问题各覆盖一遍：
1. 客户端/网关超时重发同一个建单或状态推进请求，只应生效一次（Idempotency-Key）；
2. 下游不可用时，消息要退避重试、不能空转打满；超过次数进死信，人工确认后可重入队。
"""

import time

import pytest

from backend.app import create_app
from backend.outbox import dispatch, requeue, stats
from backend.storage import connect


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return create_app(tmp_path_factory.mktemp("idem") / "test.db")


@pytest.fixture()
def fresh(tmp_path):
    """每个用例一个干净库，投递次数才可断言。"""
    return create_app(tmp_path / "fresh.db")


def post(c, url, key=None, **data):
    headers = {"X-TraceKit": "1"}
    if key:
        headers["Idempotency-Key"] = key
    return c.post("/api/" + url, headers=headers, json=data)


def sign(app, name):
    c = app.test_client()
    assert post(c, "login", login=name, password="trace123").status_code == 200
    return c


def test_repeat_create_with_same_key_hits_once(app):
    db = connect(app.config["DATABASE"])
    user = sign(app, "yurong")
    before = db.execute("SELECT COUNT(*) AS n FROM issues").fetchone()["n"]
    first = post(user, "projects/1/issues", key="retry-0001", title="导出后表头丢失")
    second = post(user, "projects/1/issues", key="retry-0001", title="导出后表头丢失")
    assert first.status_code == 201 and second.status_code == 201
    assert first.json["id"] == second.json["id"]
    assert second.headers.get("Idempotent-Replay") == "1"
    # 只建出一张工单、一条消息，重试没有副作用
    assert db.execute("SELECT COUNT(*) AS n FROM issues").fetchone()["n"] == before + 1
    rows = db.execute(
        "SELECT COUNT(*) AS n FROM outbox WHERE aggregate_id=?", (first.json["id"],)
    ).fetchone()["n"]
    assert rows == 1
    db.close()


def test_idempotency_key_is_scoped_by_user(app):
    lead, user = sign(app, "admin"), sign(app, "ligen")
    a = post(user, "projects/1/issues", key="shared-key", title="分页跳转后空白")
    b = post(lead, "projects/1/issues", key="shared-key", title="分页跳转后空白")
    # 同一个键在不同用户下互不影响，各建各的
    assert a.status_code == 201 and b.status_code == 201
    assert a.json["id"] != b.json["id"]


def test_no_key_keeps_original_behaviour(app):
    user = sign(app, "yurong")
    a = post(user, "projects/1/issues", title="移动端列表下拉不刷新")
    b = post(user, "projects/1/issues", title="移动端列表下拉不刷新")
    assert a.status_code == 201 and b.status_code == 201
    assert a.json["id"] != b.json["id"]


def test_invalid_key_is_rejected(app):
    user = sign(app, "yurong")
    r = post(user, "projects/1/issues", key="有空格 的键", title="非法幂等键")
    assert r.status_code == 400


def test_transition_replay_does_not_advance_twice(app):
    db = connect(app.config["DATABASE"])
    lead, user = sign(app, "admin"), sign(app, "yurong")
    i = post(user, "projects/1/issues", title="筛选项切换后计数不同步").json["id"]
    body = dict(
        action="分诊",
        version=1,
        owner=3,
        kind="缺陷",
        module="前端界面",
        priority="P1",
        note="先看数据同步",
    )
    first = post(lead, f"issues/{i}", key="triage-once", **body)
    replay = post(lead, f"issues/{i}", key="triage-once", **body)
    assert first.status_code == 200 and replay.status_code == 200
    assert replay.json["version"] == 2 == first.json["version"]
    assert replay.headers.get("Idempotent-Replay") == "1"
    # 版本只前进一步，活动记录与消息都只有一条
    assert db.execute("SELECT version FROM issues WHERE id=?", (i,)).fetchone()[0] == 2
    n = db.execute(
        "SELECT COUNT(*) AS n FROM events WHERE issue=? AND action='分诊'", (i,)
    ).fetchone()["n"]
    assert n == 1
    db.close()


def test_failed_request_does_not_lock_the_key(app):
    user = sign(app, "yurong")
    bad = post(user, "projects/1/issues", key="after-error", title="")
    assert bad.status_code == 400
    # 失败不占位：改正后同一个键还能正常建单
    good = post(user, "projects/1/issues", key="after-error", title="标题补齐后重试")
    assert good.status_code == 201 and good.json["id"] > 0


def test_dispatch_backs_off_before_retry(fresh):
    db = connect(fresh.config["DATABASE"])
    user = sign(fresh, "yurong")
    post(user, "projects/1/issues", title="离线后重新登录状态丢失")

    def boom(row):
        raise RuntimeError("下游不可用")

    first = dispatch(db, boom)
    assert first["failed"] == 1 and first["dead"] == 0
    row = db.execute("SELECT * FROM outbox WHERE status='pending'").fetchone()
    assert row["attempts"] == 1 and row["visible_at"] > int(time.time())
    # 还没到退避时间，不会再打一次下游
    assert dispatch(db, boom)["failed"] == 0
    assert dispatch(db, boom)["sent"] == 0
    # 到点后正常投递
    assert dispatch(db, lambda r: None, now=row["visible_at"])["sent"] == 1
    db.close()


def test_dispatch_moves_to_dead_then_requeue(fresh):
    db = connect(fresh.config["DATABASE"])
    user = sign(fresh, "yurong")
    post(user, "projects/1/issues", title="导出 Excel 时列顺序错乱")

    def boom(row):
        raise RuntimeError("下游持续 500")

    clock = int(time.time())
    for step in range(3):
        result = dispatch(db, boom, max_attempts=3, now=clock + step * 3600)
    assert result["dead"] == 1
    assert stats(db)["dead"] == 1
    # 死信不再自动重试
    assert dispatch(db, boom, max_attempts=3, now=clock + 10 * 3600)["dead"] == 0
    assert requeue(db) == 1
    assert dispatch(db, lambda r: None)["sent"] == 1
    db.close()


def test_requeue_endpoint_admin_only(fresh):
    lead, dev = sign(fresh, "admin"), sign(fresh, "ligen")
    assert post(dev, "projects/1/requeue").status_code == 403
    assert post(lead, "projects/1/requeue").status_code == 200
    body = lead.get("/api/projects/1/outbox").json
    assert "dead" in body and "stats" in body


def test_admin_operations_are_project_scoped(fresh):
    lead = sign(fresh, "admin")
    for project in (1, 2):
        assert post(lead, f"projects/{project}/issues", title="导入测试").status_code == 201

    def queue(project):
        return lead.get(f"/api/projects/{project}/outbox").json

    one, two = queue(1), queue(2)
    assert one["stats"]["pending"] == len(one["pending"]) == 1
    assert two["stats"]["pending"] == len(two["pending"]) == 1
    first, second = one["pending"][0]["id"], two["pending"][0]["id"]
    assert first != second
    db = connect(fresh.config["DATABASE"])
    try:
        db.execute("UPDATE outbox SET status='dead'")
        db.commit()
        assert stats(db)["dead"] == 2
        assert len(queue(1)["dead"]) == 1
        retry = "projects/1/requeue"
        assert post(lead, retry, ids=[]).json["requeued"] == 0
        assert post(lead, retry, ids=None).status_code == 400
        assert post(lead, retry, ids=[second]).json["requeued"] == 0
        assert post(lead, retry).json["requeued"] == 1
        assert queue(2)["stats"]["dead"] == 1
        assert post(lead, "projects/2/requeue", ids=[first, second]).json["requeued"] == 1
        assert post(lead, "projects/1/dispatch").json["sent"] == 1
        assert queue(2)["stats"]["pending"] == 1
        assert dispatch(db)["sent"] == 1
        assert stats(db)["sent"] == 2
    finally:
        db.close()


def test_replay_commit_failure_is_atomic(fresh, monkeypatch):
    from backend import idempotency

    user = sign(fresh, "yurong")
    path = "projects/1/issues"
    payload = dict(key="commit-failure", title="提交回放时模拟存储异常")

    def fail(*args):
        raise RuntimeError("simulated response-store failure")

    with monkeypatch.context() as patch:
        patch.setattr(idempotency, "finish", fail)
        assert post(user, path, **payload).status_code == 500
    db = connect(fresh.config["DATABASE"])
    try:
        assert not db.execute("SELECT 1 FROM idempotency").fetchone()
        assert not db.execute("SELECT 1 FROM issues WHERE title=?", (payload["title"],)).fetchone()
        assert stats(db)["pending"] == 0
        assert post(user, path, **payload).status_code == 201
        assert stats(db)["pending"] == 1
    finally:
        db.close()


def test_replay_rechecks_assignment(fresh):
    lead, member = sign(fresh, "admin"), sign(fresh, "yurong")
    pid = post(lead, "projects", name="改派后查看范围").json["id"]
    triage = dict(action="分诊", kind="缺陷", module="其他", priority="P2")
    ticket = post(lead, f"projects/{pid}/issues", title="列表显示失败").json["id"]
    route = f"issues/{ticket}"
    assert post(lead, route, owner=2, version=1, **triage).status_code == 200
    comment = dict(key="comment-retry", action="评论", note="请求复查", version=2)
    assert post(member, route, **comment).status_code == 200
    assert post(lead, route, owner=3, version=3, **triage).status_code == 200
    assert post(member, route, **comment).status_code == 404
    assert lead.get("/api/" + route).json["version"] == 4


def test_replay_filters_previous_neighbours(fresh):
    lead, member = sign(fresh, "admin"), sign(fresh, "yurong")
    pid = post(lead, "projects", name="相似工单范围").json["id"]
    path = f"projects/{pid}/issues"
    first = post(lead, path, title="报表列表显示失败").json["id"]
    other = post(member, path, title="报表列表显示失败").json["id"]
    triage = dict(action="分诊", kind="缺陷", module="其他", priority="P2")
    assert post(lead, f"issues/{first}", owner=2, version=1, **triage).status_code == 200
    comment = dict(action="评论", key="related", note="需要核实", version=1)
    saved = post(member, f"issues/{other}", **comment)
    assert [r["id"] for r in saved.json["related"]] == [first]
    assert post(lead, f"issues/{first}", owner=3, version=2, **triage).status_code == 200
    replay = post(member, f"issues/{other}", **comment)
    assert replay.headers["Idempotent-Replay"] == "1"
    assert replay.json["related"] == [] and replay.json["version"] == 2
