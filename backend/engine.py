"""Deterministic offline triage. No network, model downloads or execution of issue content."""

import re
from collections import Counter
from .roles import MEMBER

RULES = {
    "缺陷": "bug error fail failed failure exception crash broken wrong incorrect 无响应 没有反应 不可用 报错 错误 失败 异常 无法 闪退 崩溃 不生效 丢失 重复提交 空白 失效 卡死 不一致 乱码 越权 500 403 401",
    "新功能": "feature request add support 新增 希望 增加 建议 支持 需要 提供 新功能 能否增加 能否做",
    "性能": "slow latency performance timeout memory 慢 耗时 延迟 性能 超时 卡顿 内存 泄漏 优化 响应时间",
    "文档": "docs documentation readme typo guide 文档 说明书 指南 示例 错别字 教程 漏字",
    "咨询": "question help how why 如何 为什么 怎么 请问 是否 帮忙 咨询 疑问",
}
# Explicit title prefixes give one extra point to the stated intent.
PREFIXES = {
    "缺陷": r"^(?:\[bug\]|bug:|缺陷[：:])",
    "新功能": r"^(?:\[feature\]|feature:|新增|增加|希望)",
    "性能": r"^(?:\[performance\]|performance:|性能[：:])",
    "文档": r"^(?:\[docs\]|docs:|文档[：:])",
    "咨询": r"^(?:\[question\]|question:|如何|怎么|为什么|请问)",
}
# Module vocabulary, suggested investigation and regression scenario
BOOK = {
    "身份认证": (
        "登录 认证 token oauth auth 密码 会话 权限 401 403 login",
        "对比正常与异常会话的过期时间、刷新顺序和权限范围。",
        "分别验证首次登录、过期后刷新和退出后重新访问。",
    ),
    "数据服务": (
        "数据库 数据 保存 导出 导入 csv excel 报表 sql 查询 数据库 database export",
        "核对写入前后的记录数、事务边界、空值和字段编码。",
        "用空集、含中文的记录和大批量数据验证读写一致性。",
    ),
    "文件存储": (
        "文件 上传 下载 附件 图片 upload download file",
        "比对文件大小、分片序号和服务端回执，确认失败发生在哪一步。",
        "覆盖空文件、大小上限和网络中断后重试。",
    ),
    "消息通知": (
        "邮件 通知 消息 消息推送 邮箱 提醒 notification email",
        "沿事件、队列、收件人逐段核对事件编号和重试次数。",
        "覆盖重复投递、取消订阅和多收件人。",
    ),
    "前端界面": (
        "页面 按钮 前端 布局 界面 移动端 表单 样式 ui 页面 渲染 列表 深色 主题",
        "对照组件状态、浏览器控制台和接口返回，缩小渲染差异范围。",
        "验证窄屏、键盘操作、刷新和空状态。",
    ),
    "接口服务": (
        "api 接口 服务 请求 http 网关 缓存 server 500",
        "沿请求编号比对网关和应用日志，记录响应码与耗时。",
        "验证正常请求、参数缺失和重复调用。",
    ),
    "其他": (
        "",
        "先复现最小场景，逐个排除环境差异并记录首次偏差。",
        "验证正常路径、边界输入和失败恢复。",
    ),
}
URGENT = "数据丢失 全站 宕机 越权 泄露 生产中断 数据损坏 outage"
HIGH = "崩溃 无法 失败 闪退 卡死 500 crash blocked 阻塞"
TYPES = list(RULES) + ["待判断"]
STATES = ["待分诊", "待处理", "处理中", "待验证", "已关闭"]
PRIORITIES = ["P0", "P1", "P2", "P3"]
FIELDS = {
    "环境": "环境|版本|environment|version",
    "复现步骤": "复现|步骤|steps",
    "预期结果": "预期|期望|expected",
    "实际结果": "实际|现象|actual|日志|logs?",
}


def hits(text, words):
    return sorted(
        {
            w
            for w in words.split()
            if (
                re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", text)
                if w.isascii()
                else w in text
            )
        }
    )


def features(text):
    terms = re.findall("[a-z0-9_]+|[\u4e00-\u9fff]+", text.lower())
    return {
        part
        for t in terms
        for part in (
            [t]
            if t.isascii() or len(t) < 2
            else [t[i : i + 2] for i in range(len(t) - 1)]
        )
    }


def overlap(a, b):
    return 2 * len(a & b) / max(1, len(a) + len(b))


def similar(title, body, history):
    a, b = features(title), features(body[:800])
    out = []
    for row in history:
        c = features(row["title"])
        if not a & c:
            continue
        d = features(row["body"][:800])
        score = (
            round(100 * (0.8 * overlap(a, c) + 0.2 * overlap(b, d)))
            if b and d
            else round(100 * overlap(a, c))
        )
        if score >= 25:
            out.append(
                dict(
                    id=row["id"],
                    title=row["title"],
                    score=score,
                    shared=sorted(a & c)[:6],
                    state=row["state"],
                    kind=row["kind"],
                    solution=row["solution"] if row["state"] == "已关闭" else "",
                )
            )
    return sorted(out, key=lambda x: (-x["score"], -x["id"]))[:3]


def analyse(title, body, history=()):
    t = title.lower()
    b = body.lower()
    scores = Counter()
    evidence = []
    for kind, words in RULES.items():
        h = hits(t, words)
        l = sorted(set(hits(b, words)) - set(h))
        scores[kind] = 3 * len(h) + min(3, len(l))
        if re.match(PREFIXES[kind], t):
            scores[kind] += 1
            evidence.append(f"{kind} · 标题前缀 +1")
        if h or l:
            evidence.append(f"{kind} · " + "、".join(h + l[:3]))
    related = similar(title, body, history)
    # Use at most one human-confirmed neighbour and never propagate predictions recursively.
    mentor = next(
        (
            r
            for r in related
            if r["score"] >= 55 and r["state"] != "待分诊" and r["kind"] in RULES
        ),
        None,
    )
    if mentor:
        scores[mentor["kind"]] += 2
        evidence.append(f"参考已分诊 #{mentor['id']} · {mentor['kind']} +2")
    (kind, top), (_, second) = scores.most_common(2)
    if top == second:
        kind = "待判断"
    strength = (
        "弱"
        if top < 3 or top == second
        else "中" if top - second < 3 or top < 6 else "强"
    )
    module = max(
        BOOK, key=lambda m: 3 * len(hits(t, BOOK[m][0])) + len(hits(b, BOOK[m][0]))
    )
    if not hits(t + " " + b, BOOK[module][0]):
        module = "其他"
    urgent = hits(t + " " + b, URGENT) + (
        ["data loss"] if "data loss" in t + " " + b else []
    )
    high = hits(t + " " + b, HIGH)
    priority = (
        "P0" if urgent else "P1" if high else "P3" if kind in ["文档", "咨询"] else "P2"
    )
    missing = [
        k
        for k, v in FIELDS.items()
        if not re.search(r"(?:" + v + r")[^\n:：]{0,16}[:：][ \t]*[^\s#]", b)
    ]
    return dict(
        kind=kind,
        priority=priority,
        module=module,
        evidence=evidence,
        strength=strength,
        scores=dict(scores),
        risk=urgent or high,
        missing=missing,
        related=related,
    )


def guide(kind, module):
    first, last = BOOK[module][1:]
    tasks = {
        "缺陷": ["保留最小复现与失败用例", first, "修复后运行原失败用例", last],
        "性能": [
            "记录相同负载下的基线和 P95",
            first,
            "比较优化前后耗时和资源峰值",
            last,
        ],
        "文档": [
            "确认目标版本与文档位置",
            "按新说明在干净环境操作一次",
            "检查链接、示例和术语",
        ],
        "新功能": ["确认受益用户和验收条件", "拆分最小实现并补充测试", last],
        "咨询": [
            "确认提问者的目标和环境",
            "提供可验证的操作示例",
            "确认答复解决了问题",
        ],
        "待判断": ["补充场景和期望行为", "由平台管理者确认问题类型"],
    }
    return tasks[kind]


def suggest(users, rows, module):
    devs = [u for u in users if u["role"] == MEMBER]

    def metric(u):
        owned = [r for r in rows if r["owner"] == u["id"]]
        load = sum(r["state"] != "已关闭" for r in owned)
        exp = sum(r["module"] == module and r["state"] == "已关闭" for r in owned)
        return dict(
            id=u["id"],
            name=u["name"],
            load=load,
            experience=exp,
            score=2 * load - min(3, exp),
        )

    return min(map(metric, devs), key=lambda m: m["score"], default=None)
