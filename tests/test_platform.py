import pytest
from backend.app import create_app
from backend.engine import analyse, guide
from backend.storage import connect


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return create_app(tmp_path_factory.mktemp("trace") / "test.db")


def post(c, url, **data):
    return c.post("/api/" + url, headers={"X-TraceKit": "1"}, json=data)


def sign(app, name):
    c = app.test_client()
    assert post(c, "login", login=name, password="trace123").status_code == 200
    return c


@pytest.mark.parametrize(
    "title,kind,pri",
    [
        ("登录失败", "缺陷", "P1"),
        ("归档后数据丢失", "缺陷", "P0"),
        ("API documentation typo", "文档", "P3"),
        ("如何配置环境", "咨询", "P3"),
        ("新增暗色主题", "新功能", "P2"),
        ("Slow API timeout", "性能", "P2"),
        ("反馈一条", "待判断", "P2"),
        ("文档错误", "待判断", "P2"),
        ("debug logs", "待判断", "P2"),
    ],
)
def test_predict(title, kind, pri):
    a = analyse(title, "")
    assert (a["kind"], a["priority"]) == (kind, pri)
    assert len(guide(kind, a["module"])) >= 2


def test_missing():
    a = analyse("报错", "环境：\n复现步骤：操作\n预期结果：成功\n实际结果：失败")
    assert a["missing"] == ["环境"]


def test_auth(app):
    c = app.test_client()
    assert c.get("/api/projects/1/issues").status_code == 401
    assert post(c, "login", login="yurong", password="bad").status_code == 401
    assert c.post("/api/login", json={}).status_code == 400
    c = sign(app, "ligen")
    assert c.get("/api/projects/1/events").status_code == 403
    assert post(c, "projects", name="test").status_code == 403
    assert post(c, "projects/1/import", repo="a/b").status_code == 403
    post(c, "logout")
    assert c.get("/api/issues/1").status_code == 401


def test_lifecycle(app):
    lead, dev, other, user = [
        sign(app, x) for x in ("admin", "yurong", "jiangqichun", "ligen")
    ]
    p = post(lead, "projects", name="test").json["id"]
    url = f"projects/{p}/issues"
    assert post(lead, "projects", name="test").status_code == 409
    assert post(user, url, title=" ").status_code == 400
    r = post(user, url, title="高亮光标")
    i = r.json["id"]
    path = f"issues/{i}"
    ver = 1

    def act(c, action, code=200, **kw):
        nonlocal ver
        res = post(c, path, action=action, version=ver, **kw)
        assert res.status_code == code, res.json
        if code == 200:
            ver += 1
            assert res.json["version"] == ver
        return res.json

    args = dict(owner=2, kind="新功能", priority="P2", module="前端界面")
    act(user, "分诊", 403, **args)
    act(lead, "分诊", 400, **{**args, "owner": 1})
    r = act(lead, "分诊", **args)
    assert r["prediction"]["kind"] == "待判断"
    preview = post(user, f"projects/{p}/preview", title="高亮光标").json
    assert preview["kind"] == "新功能" and preview["related"][0]["score"] == 100
    assert not post(user, "projects/2/preview", title="高亮光标").json["related"]
    act(other, "开始处理", 404)
    act(user, "开始处理", 403)
    act(lead, "验证通过", 409, note="测试")
    act(dev, "开始处理")
    act(dev, "更新清单", 400, checked=[-1])
    act(dev, "提交验证", 400, note="done")
    act(dev, "更新清单", checked=[0, 1, 2])
    act(dev, "提交验证", note="初稿")
    act(dev, "验证通过", 403, note="ok")
    assert act(lead, "退回", note="失败")["checked"] == []
    act(dev, "更新清单", checked=[0, 1, 2])
    act(dev, "提交验证", note="修正版")
    assert act(lead, "验证通过", note="ok")["closed"]
    assert (
        post(user, f"projects/{p}/preview", title="高亮光标").json["related"][0][
            "solution"
        ]
        == "修正版"
    )
    act(user, "评论", note="补充")
    assert post(user, path, action="评论", version=1, note="过期").status_code == 409
    r = act(lead, "重新打开", note="重现")
    assert r["closed"] is None and r["solution"] == "" and r["state"] == "处理中"
    assert len(r["events"]) == ver
    assert len(lead.get("/api/" + url).json) == 1


def test_import(app, monkeypatch):
    lead = sign(app, "admin")
    url = "projects/1/import"
    row = {"number": 101, "title": "API error", "body": None}
    assert post(lead, url, repo="https://example.com").status_code == 400

    def local(items):
        return post(lead, url, repo="foo/Bar", items=items)

    assert local([row, {}]).status_code == 400
    assert local(
        [row, dict(row, pull_request={}), dict(row, state="closed")]
    ).json == dict(count=1, skipped=0)
    assert local([row]).json == dict(count=0, skipped=1)

    class Reply:
        status_code = 200

        def json(self):
            return [row, dict(row, number=102), dict(row, number=103, pull_request={})]

    monkeypatch.setattr("backend.app.requests.get", lambda *a, **kw: Reply())
    assert post(lead, url, repo="foo/bar").json == dict(count=1, skipped=1)
    Reply.status_code = 403
    assert post(lead, url, repo="foo/bar").status_code == 502


def test_team(tmp_path):
    p = tmp_path / "team.db"
    c = create_app(p, False).test_client()
    assert c.get("/api/session").json["demo"] == []
    assert post(c, "login", login="admin", password="trace123").status_code == 401
    db = connect(p)
    assert not db.execute("SELECT * FROM issues").fetchall()
    db.close()
