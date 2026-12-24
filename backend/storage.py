import sqlite3
from pathlib import Path
import json
import time
from werkzeug.security import generate_password_hash
from . import outbox
from .roles import ADMIN, MEMBER
from .engine import analyse, STATES, guide

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
 id INTEGER PRIMARY KEY, login TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
 name TEXT NOT NULL, role TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS projects(
 id INTEGER PRIMARY KEY,name TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS issues(
 id INTEGER PRIMARY KEY, project INTEGER NOT NULL REFERENCES projects(id),
 author INTEGER NOT NULL REFERENCES users(id), title TEXT NOT NULL,body TEXT NOT NULL,
 kind TEXT NOT NULL,module TEXT NOT NULL,priority TEXT NOT NULL,
 state TEXT NOT NULL,owner INTEGER REFERENCES users(id), prediction TEXT NOT NULL,
 checked TEXT DEFAULT '[]', solution TEXT DEFAULT '', source TEXT,
 created INTEGER NOT NULL,updated INTEGER NOT NULL, closed INTEGER,
 version INTEGER DEFAULT 1, UNIQUE(project,source));
CREATE INDEX IF NOT EXISTS by_project ON issues(project,id);
CREATE TABLE IF NOT EXISTS events(
 id INTEGER PRIMARY KEY, issue INTEGER NOT NULL REFERENCES issues(id),
 actor INTEGER NOT NULL REFERENCES users(id),action TEXT NOT NULL,
 note TEXT NOT NULL,created INTEGER NOT NULL,
 version INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS by_issue ON events(issue,id);
CREATE TABLE IF NOT EXISTS outbox(
 id INTEGER PRIMARY KEY, aggregate TEXT NOT NULL, aggregate_id INTEGER NOT NULL,
 version INTEGER NOT NULL DEFAULT 0, action TEXT NOT NULL,
 payload TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'pending',
 attempts INTEGER NOT NULL DEFAULT 0, visible_at INTEGER NOT NULL DEFAULT 0,
 created INTEGER NOT NULL, sent INTEGER, error TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS outbox_pending ON outbox(status,id);
CREATE TABLE IF NOT EXISTS consumed(
 key TEXT PRIMARY KEY, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS idempotency(
 key TEXT PRIMARY KEY, actor INTEGER NOT NULL, path TEXT NOT NULL,
 status INTEGER NOT NULL DEFAULT 0, body TEXT NOT NULL DEFAULT '',
 created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS idem_age ON idempotency(created);
CREATE TABLE IF NOT EXISTS project_sources(
 project INTEGER PRIMARY KEY REFERENCES projects(id), url TEXT NOT NULL, ref TEXT NOT NULL,
 commit_id TEXT NOT NULL, pulled INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS snapshots(
 id INTEGER PRIMARY KEY, project INTEGER NOT NULL REFERENCES projects(id),
 number INTEGER NOT NULL, author INTEGER NOT NULL REFERENCES users(id),
 issue INTEGER REFERENCES issues(id), parent INTEGER REFERENCES snapshots(id),
 note TEXT NOT NULL, label TEXT NOT NULL, created INTEGER NOT NULL, state TEXT NOT NULL,
 released INTEGER, publisher INTEGER REFERENCES users(id),
 source TEXT NOT NULL, ref TEXT NOT NULL, commit_id TEXT NOT NULL,
 digest TEXT NOT NULL, bytes_count INTEGER NOT NULL, file_count INTEGER NOT NULL,
 manifest TEXT NOT NULL, UNIQUE(project,number), UNIQUE(project,released));
CREATE INDEX IF NOT EXISTS issue_snapshots ON snapshots(issue,id);
CREATE TABLE IF NOT EXISTS source_blobs(digest TEXT PRIMARY KEY, content BYTEA NOT NULL);
"""
DEMO = [
    ("admin", "丁沈昊", ADMIN),
    ("yurong", "余容", MEMBER),
    ("ligen", "李根", MEMBER),
    ("jiangqichun", "蒋奇纯", MEMBER),
]


def connect(path):
    """打开连接并启用 WAL：多实例可同时读，写操作互斥但不会把读者一起卡住。

    WAL 是持久设置，第一次打开即写进数据库；busy_timeout 让并发写在锁等待上重试而不是
    立刻抛「database is locked」，这正是单 SQLite 文件支撑多进程的关键前提。
    """
    if path == "postgresql":
        from .postgres import Database
        return Database()
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA busy_timeout=5000")
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=NORMAL")
    except sqlite3.OperationalError:  # 只读介质或网络盘退化为默认日志模式
        pass
    return db


def insert_id(db, sql, args):
    if getattr(db, "postgres", False):
        row = db.execute(sql + " RETURNING id", args).fetchone()
        return row["id"] if row else None
    return db.execute(sql, args).lastrowid


def now():
    return int(time.time())


def event(db, i, actor, action, note="", stamp=None, version=0):
    """写一条活动记录。幂等键为 (工单, 版本, 动作)：同一次推进重试不会重复留痕。"""
    cur = db.execute(
        "INSERT INTO events(issue,actor,action,note,created,version) VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING",
        (i, actor, action, note, stamp or now(), version),
    )
    return cur.rowcount == 1


def insert(db, p, author, title, body, history=(), source=None, stamp=None, emit=True):
    rec = analyse(title, body, history)
    rec.pop("related")
    t = stamp or now()
    i = insert_id(db,
        """INSERT INTO issues(project,author,title,body,kind,module,priority,state,prediction,source,created,updated)
    VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            p,
            author,
            title,
            body,
            rec["kind"],
            rec["module"],
            rec["priority"],
            STATES[0],
            json.dumps(rec, ensure_ascii=False),
            source,
            t,
            t,
        ),
    )
    event(db, i, author, "导入 Issue" if source else "创建 Issue", source or "", t, 1)
    # 与工单写入同一事务投递一条 outbox 消息；seed 造历史数据时不发消息。
    if emit:
        outbox.record(
            db,
            "issue",
            i,
            1,
            "created",
            dict(
                id=i,
                project=p,
                author=author,
                kind=rec["kind"],
                module=rec["module"],
                priority=rec["priority"],
                source=source,
            ),
        )
    return i


# Scenario, reproduction context, outcome (only exposed for completed cases).
EXAMPLES = [
    (
        "登录后刷新页面，Token 失效导致 401 错误",
        "刷新后请求返回 401",
        "将刷新请求串行处理，待新令牌写入后重试。",
    ),
    ("文件上传失败时重试按钮无响应", "断开网络后点击重试", "清除旧上传任务后再入队。"),
    ("新增项目成员批量邀请功能", "需要一次邀请多名成员", "增加收件人预览和去重。"),
    (
        "仪表盘首次加载耗时超过 3 秒",
        "冷启动时耗时约 3.4 秒",
        "合并首屏查询并按需加载统计。",
    ),
    ("API 文档中缺少分页参数示例", "找不到分页字段解释", "补充页码和边界示例。"),
    ("如何配置邮件通知频率？", "希望关闭每日摘要", "在个人设置中按事件订阅。"),
    ("导出 CSV 文件时中文乱码", "用 Excel 打开中文字段", "导出时写入 UTF-8 BOM。"),
    (
        "消息通知重复发送，刷新后仍有异常",
        "同一事件产生两条消息",
        "按事件和接收人去重。",
    ),
    ("希望支持深色主题切换", "夜间需要低亮度界面", "增加主题变量并记住偏好。"),
    (
        "列表翻页后筛选条件丢失",
        "选中状态并切换到第二页",
        "将筛选条件保存到查询参数中。",
    ),
    ("数据库慢查询导致接口超时", "连续查询三个月的记录", "按项目和时间建立复合索引。"),
    (
        "登录状态下切换账号后权限异常",
        "切换到访客后仍能看到管理入口",
        "按用户隔离路由缓存。",
    ),
    ("README 安装指南的命令有误", "新环境照步骤执行无法启动", "更新工作目录说明。"),
    ("移动端表单校验提示布局错误", "窄屏下提示文字遮挡按钮", "改用自适应高度。"),
    ("希望增加附件拖拽排序", "需要手动调整顺序", "增加键盘与拖拽两种方式。"),
    ("文件下载中断后无法恢复", "断网后恢复连接", "记录断点并对比文件版本。"),
    ("如何更改 OAuth 回调地址？", "迁移域名后需要修改配置", "提供配置示例并验证跳转。"),
    (
        "图片列表滚动卡顿，内存占用过高",
        "快速滚动两百张缩略图",
        "限制并行解码并释放不可见图片。",
    ),
    ("接口返回 500，订单保存失败", "提交含空备注的订单", "补齐可选字段默认值。"),
    ("新增自定义报表导出模板", "希望保存常用列组合", "保存列配置和排序。"),
    ("通知设置页面空白", "首次打开设置页", "为空配置设置默认值。"),
    ("文档补充文件上传大小说明", "未列出大小上限", "在上传章节加上限值。"),
    ("登录后刷新页面偶发 401 错误", "刷新后请求返回 401", "串行刷新并验证并发请求。"),
    (
        "项目归档后恢复时出现数据丢失",
        "恢复归档后，部分描述为空",
        "恢复时保留历史描述字段。",
    ),
]


def seed(db, p, count):
    import random

    rng = random.Random(37 + p)
    base = now()
    for j in reversed(range(count)):
        title, detail, fix = EXAMPLES[(j + 23 if j < 1 else 23 - j) % 24]
        if j >= 24:
            title = ["", "旧版 · ", "预发布 · ", "测试环境 · "][j // 24] + title
        t = base - int((j / count) ** 1.25 * 27 * 86400) - rng.randint(60, 3600)
        body = "环境：Web 2.4 / Chrome\n实际结果：" + detail
        if j % 3:
            body += (
                "\n复现步骤：进入项目后，"
                + detail
                + "。\n预期结果：操作成功且内容与配置一致。"
            )
        i = insert(db, p, 2 + j % 3, title, body, stamp=t, emit=False)
        n = (
            [0, 0, 2, 1, 3, 0, 2, 1, 3, 2, 1, 0, 2, 1, 0, 2, 1, 3, 0, 1][j]
            if j < 20
            else 4
        )
        owner = 2 + (j + 1 + (j // 3) % 2) % 3
        if not n:
            continue
        finish = min(base - 30, t + rng.randint(1200, 5 * 86400))
        for k in range(1, n + 1):
            event(
                db,
                i,
                [1, 1, owner, owner, 1][k],
                STATES[k],
                ["", "已分派", "", fix, "回归通过"][k],
                t + (finish - t) * k // n,
                k,
            )
        kind, module = db.execute(
            "SELECT kind,module FROM issues WHERE id=?", (i,)
        ).fetchone()

        if kind == "待判断":
            kind = "缺陷"
        if "OAuth 回调" in title:
            kind = "咨询"
        if "安装指南" in title:
            kind = "文档"
        db.execute(
            "UPDATE issues SET kind=?,owner=?,state=?,checked=?,solution=?,updated=?,closed=? WHERE id=?",
            (
                kind,
                owner,
                STATES[n],
                json.dumps(list(range(len(guide(kind, module))))) if n >= 3 else "[]",
                fix if n >= 3 else "",
                finish,
                finish if n == 4 else None,
                i,
            ),
        )


def migrate(db):
    """把旧库升级到带幂等键与可靠投递的结构，可重复执行。

    events 在 V3 及以前没有版本号，无法判断「同一动作是否重复」。这里补列并用自增 id
    回填历史行，再建 (工单, 版本, 动作) 唯一索引，之后的重复写入会被直接忽略。

    outbox 的 visible_at 是重试退避的可见时间：老消息补 0，表示立即可投，不会因为升级
    把积压消息卡住。
    """
    columns = {r["name"] for r in db.execute("PRAGMA table_info(outbox)")}
    if "visible_at" not in columns:
        db.execute("ALTER TABLE outbox ADD COLUMN visible_at INTEGER NOT NULL DEFAULT 0")
    db.execute("CREATE INDEX IF NOT EXISTS outbox_due ON outbox(status,visible_at,id)")

    columns = {r["name"] for r in db.execute("PRAGMA table_info(events)")}
    if "version" not in columns:
        db.execute("ALTER TABLE events ADD COLUMN version INTEGER NOT NULL DEFAULT 0")
        db.execute("UPDATE events SET version=id")
    try:
        db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS events_idem ON events(issue,version,action)"
        )
    except sqlite3.IntegrityError:
        # 极端情况下旧数据存在完全相同的活动行，保留最早一条后再建索引。
        db.execute(
            "DELETE FROM events WHERE id NOT IN ("
            "SELECT MIN(id) FROM events GROUP BY issue,version,action)"
        )
        db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS events_idem ON events(issue,version,action)"
        )


def initialize(path, demo):
    if path != "postgresql":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = connect(path)
    if getattr(db, "postgres", False):
        from .postgres import schema
        schema(db, SCHEMA)
    else:
        db.executescript(SCHEMA)
        with db:
            migrate(db)
    # Migrate installed team databases without touching accounts or issue ownership.
    if (
        path != "postgresql" and not demo
        and db.execute(
            "SELECT 1 FROM users WHERE role IN ('负责人','报告人','测试','开发')"
        ).fetchone()
    ):
        backup = Path(str(path) + ".before-v3")
        if not backup.exists():
            target = sqlite3.connect(backup)
            try:
                db.backup(target)
            finally:
                target.close()
        with db:
            db.execute("UPDATE users SET role=? WHERE role='负责人'", (ADMIN,))
            db.execute(
                "UPDATE users SET role=? WHERE role IN ('报告人','测试','开发')",
                (MEMBER,),
            )
    with db:
        if not db.execute("SELECT 1 FROM projects").fetchone():
            if demo:
                db.executemany(
                    "INSERT INTO users(login,password,name,role) VALUES(?,?,?,?)",
                    [(u, generate_password_hash("trace123"), n, r) for u, n, r in DEMO],
                )
                db.executemany(
                    "INSERT INTO projects(name) VALUES(?)",
                    [("Atlas Web",), ("Mobile App",)],
                )
                seed(db, 1, 82)
                seed(db, 2, 12)
            else:
                db.execute("INSERT INTO projects(name) VALUES('我的项目')")
    db.close()
