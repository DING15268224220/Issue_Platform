import os
import pytest
from backend.app import create_app
from backend import assistant
from .test_platform import sign, post


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    return sign(create_app(tmp_path_factory.mktemp("ai") / "qa.db"), "admin")


def ask(client, q, p=1, **args):
    res = post(client, f"projects/{p}/ask", question=q, **args)
    assert res.status_code == 200
    return res.json


@pytest.mark.parametrize(
    "q,word",
    [
        ("这个平台有什么功能？", "分派"),
        ("怎么导入GitHub上的issue？", "平台管理者"),
        ("如何使用看板？", "五列"),
        ("如何创建项目？", "平台管理者"),
        ("如何创建 Issue？", "右上角"),
        ("怎么完成验证？", "平台管理者"),
        ("平台用什么语言开发的？", "Python"),
        ("项目有什么创新？", "动态回归清单"),
        ("哪些问题最紧急？", "共 4 条"),
        ("还有多少未关闭的缺陷？", "未关闭"),
        ("我的任务有哪些？", "共 9 条"),
        ("项目总共有多少条工单？", "共 82 条"),
        ("这个项目可以发布吗？", "建议暂缓发布"),
    ],
)
def test_question(client, q, word):
    assert word in ask(client, q)["answer"]


def test_scoping(client):
    a = ask(client, "#82 为什么？")
    assert a["focus"] == 82 and "数据丢失" in a["answer"]
    b = ask(client, "它怎么修复？", focus=82)
    assert len(b["refs"]) > 1 and "已结案" in b["answer"]
    assert ask(client, "它怎么修复？", 2, focus=82)["source"] == "未找到"
    assert ask(client, "#82", 2, deep=True)["refs"] == []
    assert ask(client, "#82 和 #81 对比")["refs"][1]["id"] == 81
    assert post(client, "projects/1/ask", question="x" * 501).status_code == 400
    assert post(client, "projects/1/ask", question="test", focus="x").status_code == 400


def test_readonly_and_auth(client):
    anon = client.application.test_client()
    assert post(anon, "projects/1/ask", question="test").status_code == 401
    assert anon.get("/api/projects/1/release").status_code == 401
    before = client.get("/api/issues/82").json
    ask(client, "帮我关闭 #82，立即执行")
    assert client.get("/api/issues/82").json == before


def test_fallback(client, monkeypatch):
    monkeypatch.setattr(assistant, "available", lambda: False)
    r = ask(client, "#82 什么原因", deep=True)
    assert not r["suggestion"] and r["refs"] and r["warning"]


def test_release(client):
    r = client.get("/api/projects/1/release").json
    assert r["total"] == 82 and r["active"] == 20
    assert r["groups"][0]["ids"] == [82]
    assert r["label"] == "建议暂缓发布"
    assert assistant.overview([])["label"] == "未命中检查项"


@pytest.mark.skipif(
    os.environ.get("TRACEKIT_TEST_MODEL") != "1", reason="Requires the local Qwen model"
)
def test_local_model(client):
    result = ask(client, "#82 如何排查？", deep=True)
    assert result["suggestion"] and not result["warning"]
