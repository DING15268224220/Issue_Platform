"""Reproducible examples, not a held-out sample from real projects."""

from backend.engine import analyse
from collections import Counter
from statistics import median, quantiles
from time import perf_counter
from backend.app import create_app
from tempfile import TemporaryDirectory

CASES = {
    "缺陷": [
        "导入文件后页面空白",
        "登录失败后无法重试",
        "Error when saving",
        "点击提交没有反应",
        "刷新后数据丢失",
        "文档链接错误",
    ],
    "性能": [
        "大表查询耗时过长",
        "搜索接口很慢",
        "memory leak on startup",
        "首屏要等十秒",
        "列表滚动卡顿",
        "缓存优化建议",
    ],
    "新功能": [
        "希望提供夜间模式",
        "Add webhook support",
        "建议增加导出入口",
        "能否做一个日历",
        "新增文档搜索",
        "支持按标签过滤",
    ],
    "文档": [
        "README 安装命令有误",
        "文档示例缺少参数",
        "typo in guide",
        "补一张架构图",
        "更新接口教程",
        "docs: wrong URL",
    ],
    "咨询": [
        "如何切换工作区",
        "How to setup?",
        "请问可以离线使用吗",
        "怎么清空历史",
        "能帮忙看下吗",
        "为什么登录失败",
    ],
}
if __name__ == "__main__":
    for k, titles in CASES.items():
        print(k, dict(Counter(analyse(t, "")["kind"] for t in titles)))
    with TemporaryDirectory() as d:
        client = create_app(d + "/eval.db").test_client()
        h = {"X-TraceKit": "1"}
        client.post(
            "/api/login", headers=h, json=dict(login="admin", password="trace123")
        )
        # N01 uses a fixed project size, even if the seed data later changes.
        url = "/api/projects/1/issues"
        initial = len(client.get(url).get_json())
        assert initial <= 100
        for i in range(initial, 100):
            response = client.post(url, headers=h, json={"title": f"列表分页显示异常 {i + 1}"})
            assert response.status_code == 201
        assert len(client.get(url).get_json()) == 100
        times = []
        for j in range(100):
            start = perf_counter()
            r = client.post(
                "/api/projects/1/preview",
                headers=h,
                json=dict(title="登录失败后无法重试", body="环境：Chrome"),
            )
            assert r.status_code == 200
            times.append((perf_counter() - start) * 1000)
        print(
            "N01 100 issues, 100 previews, ms P50/P95",
            round(median(times), 2),
            round(quantiles(times, n=100)[94], 2),
        )
