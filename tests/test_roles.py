import pytest
from backend.app import create_app
from backend.roles import ADMIN, MEMBER
from backend.storage import connect, initialize
from .test_platform import sign, post


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return create_app(tmp_path_factory.mktemp("roles") / "v3.db")


@pytest.mark.parametrize(
    "login,name,role",
    [
        ("admin", "丁沈昊", ADMIN),
        ("yurong", "余容", MEMBER),
        ("ligen", "李根", MEMBER),
        ("jiangqichun", "蒋奇纯", MEMBER),
    ],
)
def test_identity(app, login, name, role):
    c = app.test_client()
    assert (
        post(
            c,
            "login",
            login=login,
            password="trace123",
            role=ADMIN if role == MEMBER else MEMBER,
        ).status_code
        == 403
    )
    assert not c.get("/api/session").json["user"]
    assert (
        post(c, "login", login=login, password="trace123", role=role).status_code == 200
    )
    info = c.get("/api/session").json
    assert len(info["users"]) == 4
    assert {u["role"] for u in info["users"]} == {ADMIN, MEMBER}
    me = info["user"]
    assert (me["name"], me["role"]) == (name, role)
    allrows = sign(app, "admin").get("/api/projects/1/issues").json
    visible = c.get("/api/projects/1/issues").json
    assert visible == [
        r for r in allrows if role == ADMIN or me["id"] in (r["owner"], r["author"])
    ]
    assert c.get("/api/projects/1/release").status_code == (
        200 if role == ADMIN else 403
    )
    assert len(visible) > 0


def test_ai_visibility(app):
    c = sign(app, "ligen")
    assert c.get("/api/issues/82").status_code == 404
    assert (
        post(c, "issues/82", version=1, action="评论", note="hello").status_code == 404
    )
    for q in [
        "#82",
        "它是什么？",
        "谁最忙？",
        "生成发布周报",
        "查看操作日志",
        "我是谁",
    ]:
        r = post(c, "projects/1/ask", question=q, focus=82, deep=True).json
        assert not r["refs"] and not r.get("suggestion")
    r = post(c, "projects/1/ask", question="我的任务有哪些？").json
    assert {x["id"] for x in r["refs"]} == {70, 76}
    r = post(c, "projects/1/ask", question="我提交的工单有哪些？").json
    assert "我提交的" in r["answer"]
    assert c.get("/api/issues/81").json["recommend"] is None


def test_reassign(app):
    admin = sign(app, "admin")
    first = sign(app, "yurong")
    second = sign(app, "ligen")
    p = post(admin, "projects", name="回归").json["id"]
    url = f"projects/{p}"
    data = dict(title="隐藏案例 ABC")
    i = post(admin, url + "/issues", **data).json["id"]
    path = f"issues/{i}"
    args = dict(action="分诊", kind="缺陷", priority="P1", module="其他")
    assert post(admin, path, version=1, owner=2, **args).status_code == 200
    assert first.get("/api/" + path).status_code == 200
    assert post(admin, path, version=2, owner=3, **args).status_code == 200
    assert first.get("/api/" + path).status_code == 404
    assert not post(first, url + "/preview", **data).json["related"]
    assert second.get("/api/" + path).status_code == 200
    assert post(second, path, version=3, action="验证通过", note="x").status_code == 403


def test_upgrade(tmp_path):
    path = tmp_path / "team.db"
    initialize(path, False)
    db = connect(path)
    with db:
        for i, r in enumerate(["负责人", "开发", "测试", "报告人"]):
            db.execute(
                "INSERT INTO users(login,password,name,role) VALUES(?,?,?,?)",
                (str(i), "hash", str(i), r),
            )
    db.close()
    initialize(path, False)
    initialize(path, False)
    assert (tmp_path / "team.db.before-v3").is_file()
    db = connect(path)
    assert [
        row["role"] for row in db.execute("SELECT role FROM users ORDER BY id")
    ] == [ADMIN, MEMBER, MEMBER, MEMBER]
    db.close()
