"""outbox 可靠投递与幂等键的用例。

覆盖四种分布式场景：
1. 新建工单只产生一条消息，且与工单同一事务落库；
2. 状态推进时版本号递增，消息版本与工单版本一致；
3. 投递完成后不再重复投递；
4. 消息重投（模拟 worker 崩溃后重放）不会重复消费，活动记录也不会重复。
"""

import pytest

from backend.app import create_app
from backend.outbox import dispatch, pending
from backend.storage import connect, event


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return create_app(tmp_path_factory.mktemp("outbox") / "test.db")


def post(c, url, **data):
    return c.post("/api/" + url, headers={"X-TraceKit": "1"}, json=data)


def sign(app, name):
    c = app.test_client()
    assert post(c, "login", login=name, password="trace123").status_code == 200
    return c


def test_create_issue_writes_one_message(app):
    db = connect(app.config["DATABASE"])
    before = len(pending(db, 500))
    user = sign(app, "yurong")
    i = post(user, "projects/1/issues", title="导出 CSV 中文乱码").json["id"]
    rows = [r for r in pending(db, 500) if r["aggregate_id"] == i]
    assert len(rows) == 1
    assert (rows[0]["version"], rows[0]["action"]) == (1, "created")
    assert rows[0]["status"] == "pending"
    assert len(pending(db, 500)) == before + 1
    db.close()


def test_transition_message_version_matches_issue(app):
    db = connect(app.config["DATABASE"])
    lead, user = sign(app, "admin"), sign(app, "yurong")
    i = post(user, "projects/1/issues", title="列表翻页后筛选条件丢失").json["id"]
    r = post(
        lead,
        f"issues/{i}",
        action="分诊",
        version=1,
        owner=2,
        kind="缺陷",
        module="前端界面",
        priority="P2",
    )
    assert r.status_code == 200 and r.json["version"] == 2
    rows = [x for x in pending(db, 500) if x["aggregate_id"] == i]
    assert sorted(x["version"] for x in rows) == [1, 2]
    db.close()


def test_dispatch_sends_once(app):
    db = connect(app.config["DATABASE"])
    first = dispatch(db, lambda row: None, 500)
    assert first["sent"] >= 2 and first["failed"] == 0
    assert pending(db, 500) == []
    # 已投递的消息不会再被取出
    assert dispatch(db, lambda row: None, 500) == dict(
        sent=0, skipped=0, failed=0, dead=0
    )
    db.close()


def test_redelivery_is_skipped(app):
    db = connect(app.config["DATABASE"])
    row = db.execute(
        "SELECT * FROM outbox WHERE status='sent' ORDER BY id LIMIT 1"
    ).fetchone()
    # 模拟 worker 处理完但未落库就崩溃，消息被重新置为待投递
    db.execute("UPDATE outbox SET status='pending' WHERE id=?", (row["id"],))
    db.commit()
    calls = []
    result = dispatch(db, calls.append, 500)
    assert result["skipped"] == 1 and calls == []
    db.execute("UPDATE outbox SET status='sent' WHERE id=?", (row["id"],))
    db.commit()
    db.close()


def test_event_key_is_idempotent(app):
    db = connect(app.config["DATABASE"])
    i = db.execute("SELECT id FROM issues ORDER BY id DESC LIMIT 1").fetchone()["id"]
    assert event(db, i, 1, "评论", "首次", version=99) is True
    # 同工单、同版本、同动作的重复写入被忽略
    assert event(db, i, 1, "评论", "重试", version=99) is False
    n = db.execute(
        "SELECT COUNT(*) AS n FROM events WHERE issue=? AND version=99", (i,)
    ).fetchone()["n"]
    assert n == 1
    db.close()


def test_admin_only_outbox_endpoints(app):
    lead, dev = sign(app, "admin"), sign(app, "ligen")
    assert post(dev, "projects/1/dispatch").status_code == 403
    body = lead.get("/api/projects/1/outbox").json
    assert "pending" in body and "stats" in body
    assert post(lead, "projects/1/dispatch").status_code == 200
