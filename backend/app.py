import json
import os
import re
import secrets
import sqlite3
from contextlib import nullcontext
from functools import wraps
from pathlib import Path

import requests
from flask import g, request, session, abort, jsonify
from werkzeug.security import check_password_hash
from werkzeug.exceptions import HTTPException

from . import assistant
from . import config, cluster, versions
from . import handoff
from . import idempotency
from . import outbox
from .web import web_app
from .roles import ADMIN, MEMBER, ROLES, issue_scope
from .storage import connect, initialize, insert, insert_id, event, now, DEMO
from .engine import TYPES, BOOK, STATES, PRIORITIES, analyse, guide, suggest, similar

ROOT = Path(__file__).resolve().parents[1]


def string(key, limit, required=True):
    v = g.data.get(key, "")
    if not isinstance(v, str) or len(v.strip()) > limit or (required and not v.strip()):
        abort(400, f"{key} 字段格式不符，请检查是否填写且不超过 {limit} 字。")
    return v.strip()


def choice(key, values):
    v = string(key, 50)
    if v not in values:
        abort(400, "无效选项")
    return v


def require_admin():
    if g.user["role"] != ADMIN:
        abort(403, "仅平台管理者可操作")


def users():
    return [dict(r) for r in g.db.execute("SELECT id,name,role FROM users ORDER BY id")]


def history(p, exclude=0, *, summary=False):
    scope, params = issue_scope(g.user)
    columns = (
        """id,title,kind,module,priority,state,owner,author,created,updated,closed,
               json_extract(prediction,'$.kind') AS initial"""
        if summary
        else "*"
    )
    if cluster.enabled():
        columns = columns.replace("json_extract(prediction,'$.kind')", "prediction::jsonb ->> 'kind'")
    return [
        dict(r)
        for r in g.db.execute(
            f"SELECT {columns} FROM issues WHERE project=? AND id!=? AND {scope} ORDER BY id DESC",
            (p, exclude, *params),
        )
    ]


def issue(i):
    scope, params = issue_scope(g.user)
    row = g.db.execute(
        f"SELECT * FROM issues WHERE id=? AND {scope}", (i, *params)
    ).fetchone()
    if row is None:
        abort(404, "工单不存在或不可访问")
    return dict(row)


def load_github(repo):
    try:
        r = requests.get(
            f"https://api.github.com/repos/{repo}/issues",
            params={
                "state": "open",
                "per_page": 30,
                "sort": "created",
                "direction": "desc",
            },
            timeout=(4, 12),
            allow_redirects=False,
        )
        if r.status_code != 200:
            abort(
                502,
                f"GitHub 返回 {r.status_code}，请检查公开仓库名称或 API 限额，也可选择离线 JSON 文件。",
            )
        rows = r.json()
        if not isinstance(rows, list):
            raise ValueError()
        return [
            (str(x["number"]), x["title"].strip()[:160], (x.get("body") or "")[:10000])
            for x in rows
            if "pull_request" not in x
            and type(x["number"]) is int
            and x["title"].strip()
        ]
    except (ValueError, KeyError, TypeError, AttributeError, requests.RequestException):
        abort(502, "无法获取 GitHub 数据，请检查网络或稍后重试。")


def transition(row):
    uid = g.user["id"]
    role = g.user["role"]
    state = row["state"]
    act = string("action", 20)
    note = string("note", 2000, False)
    updates = {}
    if act == "评论":
        if not note:
            abort(400, "请填写评论")
    elif act == "分诊":
        require_admin()
        if state not in STATES[:2]:
            abort(409, "当前状态不可分诊")
        owner = g.data.get("owner")
        if type(owner) != int or owner not in [
            u["id"] for u in users() if u["role"] == MEMBER
        ]:
            abort(400, "请选择普通用户作为处理人")
        updates = dict(
            kind=choice("kind", TYPES[:-1]),
            module=choice("module", BOOK),
            priority=choice("priority", PRIORITIES),
            owner=owner,
            state="待处理",
        )
        note = " · ".join(
            [
                updates["kind"],
                updates["module"],
                updates["priority"],
                next(u["name"] for u in users() if u["id"] == owner),
                note,
            ]
        ).rstrip(" ·")
    elif act in ("开始处理", "更新清单", "提交验证"):
        if role != MEMBER or uid != row["owner"]:
            abort(403, "请由当前受派的普通用户操作")
        if state != ("待处理" if act == "开始处理" else "处理中"):
            abort(409, "状态不匹配")
        if act == "开始处理":
            updates["state"] = "处理中"
        else:
            count = len(guide(row["kind"], row["module"]))
            if act == "更新清单":
                checked = g.data.get("checked")
                if not isinstance(checked, list) or any(
                    type(x) != int or not 0 <= x < count for x in checked
                ):
                    abort(400, "清单格式有误")
                updates["checked"] = json.dumps(sorted(set(checked)))
                note = f"已完成 {len(set(checked))}/{count}"
            else:
                if len(json.loads(row["checked"])) != count or not note:
                    abort(400, "请完成全部清单并填写解决方案")
                updates.update(state="待验证", solution=note)
    elif act in ("验证通过", "退回", "重新打开"):
        require_admin()
        if state != ("已关闭" if act == "重新打开" else "待验证"):
            abort(409, "当前状态无法执行此操作")
        if not note:
            abort(400, "请填写验证结果或原因")
        if act == "验证通过":
            updates.update(state="已关闭", closed=now())
        else:
            updates.update(state="处理中", closed=None, checked="[]", solution="")
    else:
        abort(400, "未知操作")
    updates["updated"] = now()
    sql = ",".join(k + "=?" for k in updates)
    new_version = row["version"] + 1
    cur = g.db.execute(
        f"UPDATE issues SET {sql},version=version+1 WHERE id=? AND version=?",
        (*updates.values(), row["id"], g.data.get("version")),
    )
    if cur.rowcount != 1:
        abort(409, "已有新的操作，请刷新工单后重试")
    note += versions.transition(row, act)
    event(g.db, row["id"], uid, act, note, version=new_version)
    # 活动记录与待投递消息都和上面的更新处在同一事务：要么全成功，要么全回滚。
    outbox.record(
        g.db,
        "issue",
        row["id"],
        new_version,
        "transition",
        dict(
            id=row["id"],
            project=row["project"],
            action=act,
            state=updates.get("state", row["state"]),
            owner=updates.get("owner", row["owner"]),
            actor=uid,
        ),
    )


def create_app(path=None, demo=True, *, secret=None, service=False, name="issue"):
    """创建 Issue 服务。

    service=True 时进入集群模式：不读 cookie，只认网关签好的身份头（见 handoff），
    因此可以起多个实例共用同一个数据库；登录与退出由网关负责。
    """
    if path is None:
        (ROOT / "data").mkdir(exist_ok=True)
        path = ROOT / "data" / ("demo-v3.db" if demo else "team.db")
    if not cluster.enabled():
        initialize(path, demo)
    app = web_app(__name__)
    secret_key = secret or os.environ.get("TRACEKIT_SECRET_KEY")
    if not secret_key:
        if service or cluster.enabled():
            raise RuntimeError("集群模式必须提供 TRACEKIT_SECRET_KEY 或 secret 参数")
        secret_key = secrets.token_bytes(32)
    app.config.update(
        SECRET_KEY=secret_key,
        SESSION_COOKIE_NAME="tracekit_cluster" if cluster.enabled() else ("tracekit_demo" if demo else "tracekit_team"),
        SESSION_COOKIE_SAMESITE="Strict",
        MAX_CONTENT_LENGTH=34 * 1024 * 1024,
        MAX_FORM_PARTS=6100,
        DATABASE=path,
        SERVICE=service,
        NAME=name,
        INTERNAL=None if cluster.enabled() else config.internal_key(path),
    )

    app.register_blueprint(versions.bp)

    @app.errorhandler(HTTPException)
    def error(e):
        body = dict(error=e.description)
        if g.get("trace"):
            body["trace"] = g.trace
        return jsonify(body), e.code

    @app.errorhandler(sqlite3.OperationalError)
    def busy(e):
        app.logger.exception("database error")
        return jsonify(error="存储暂不可用，请稍后重试"), 503

    @app.errorhandler(Exception)
    def unexpected(e):
        if isinstance(e, HTTPException):
            body = dict(error=e.description)
            if g.get("trace"):
                body["trace"] = g.trace
            return jsonify(body), e.code
        if isinstance(e, sqlite3.OperationalError):
            app.logger.exception("database error")
            return jsonify(error="存储暂不可用，请稍后重试"), 503
        app.logger.exception("unhandled error")
        body = dict(error="服务器内部错误，请稍后重试")
        if g.get("trace"):
            body["trace"] = g.trace
        return jsonify(body), 500

    @app.before_request
    def before():
        if not request.path.startswith("/api/"):
            return
        g.db = connect(path)
        g.trace = request.headers.get("X-Request-Id", "")
        if request.method == "POST":
            if request.headers.get("X-TraceKit") != "1":
                abort(400, "请求格式有误")
            if request.endpoint == "versions.create" and request.mimetype == "multipart/form-data":
                g.data = request.form
            elif request.is_json and (request.content_length or 0) <= 150000:
                g.data = request.get_json()
            elif request.is_json:
                abort(413, "请求过大")
            else:
                abort(400, "请求格式有误")
            if not isinstance(g.data, dict):
                abort(400, "需要 JSON 对象")
        if service:
            # 集群模式：身份只来自网关注入的签名头，实例本身不持有会话。
            if request.path in ("/api/login", "/api/logout"):
                abort(405, "登录与退出由网关处理")
            g.user = None
            actor = handoff.decode(
                app.config["INTERNAL"],
                request.headers.get(handoff.ACTOR, ""),
                request.headers.get(handoff.SIGN, ""),
                request.path,
            )
            if request.headers.get(handoff.ACTOR) and not actor:
                abort(401, "请求签名无效，请检查网关与实例的密钥是否一致")
            if actor:
                g.user = g.db.execute(
                    "SELECT id,name,role FROM users WHERE id=?", (actor["id"],)
                ).fetchone()
                if not g.user or g.user["role"] != actor["role"]:
                    abort(401, "请先登录")
            if not g.user and request.path != "/api/session":
                abort(401, "请先登录")
            return
        g.user = g.db.execute(
            "SELECT id,name,role FROM users WHERE id=?", (session.get("id"),)
        ).fetchone()
        if not g.user and request.path not in ("/api/login", "/api/session"):
            abort(401, "请先登录")

    @app.after_request
    def secure(res):
        res.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
        res.headers["X-Content-Type-Options"] = "nosniff"
        if request.path.startswith("/api/"):
            res.headers["Cache-Control"] = "no-store"
        if g.get("trace"):
            res.headers["X-Request-Id"] = g.trace
        if service or cluster.enabled():
            res.headers["X-Served-By"] = app.config["NAME"]
        return res

    @app.get("/healthz")
    def health():
        """实例自检：默认只返回存活状态，详细指标需内部密钥。"""
        probe = connect(path)
        try:
            probe.execute("SELECT 1 FROM issues LIMIT 1").fetchone()
            probe.execute("SELECT 1 FROM users LIMIT 1").fetchone()
        finally:
            probe.close()
        body = dict(
            ok=True,
            service="issue",
            name=app.config["NAME"],
            mode=("cluster" if service or cluster.enabled() else "standalone"),
        )
        # 只有带内部密钥的请求才返回详细诊断信息
        internal = app.config["INTERNAL"]
        provided = request.headers.get("X-Internal-Key", "").encode()
        if internal and secrets.compare_digest(provided, internal):
            probe = connect(path)
            try:
                total = probe.execute("SELECT COUNT(*) AS n FROM issues").fetchone()["n"]
                box = outbox.stats(probe)
            finally:
                probe.close()
            body.update(issues=total, outbox=box, database=str(path))
        return jsonify(body)

    @app.teardown_request
    def cleanup(exc):
        if "db" in g:
            g.db.close()

    def once():
        """处理 Idempotency-Key：首请求占位并继续，重复请求回放已完成的结果。

        返回响应表示「这次不用再执行业务」，返回 None 表示「首次请求，照常处理」。
        """
        value = request.headers.get("Idempotency-Key")
        if request.method != "POST" or not value or not g.get("user"):
            return None
        try:
            key = idempotency.key_of(g.user["id"], request.path, value)
            cached = idempotency.begin(g.db, key, g.user["id"], request.path)
        except ValueError as exc:
            abort(400, str(exc))
        except idempotency.InFlight:
            abort(409, "相同请求正在处理中，请稍后重试")
        if cached is None:
            g.idem = key
            return None
        body = cached["body"]
        if request.endpoint == "item":
            # An earlier assignee may no longer see this ticket or its neighbours.
            row = issue(request.view_args["i"])
            if body.get("related") and g.user["role"] != ADMIN:
                candidates = [r["id"] for r in body["related"]]
                scope, params = issue_scope(g.user)
                placeholders = ",".join("?" for _ in candidates)
                visible = {r["id"] for r in g.db.execute(
                    f"SELECT id FROM issues WHERE project=? AND id IN ({placeholders}) AND {scope}",
                    (row["project"], *candidates, *params),
                )}
                body["related"] = [r for r in body["related"] if r["id"] in visible]
        res = app.response_class(
            json.dumps(body, ensure_ascii=False),
            status=cached["status"],
            mimetype="application/json",
        )
        res.headers["Idempotent-Replay"] = "1"
        return res

    def idempotent(view):
        """给写接口加幂等：成功了才存结果，失败要撤销占位，别把错误也缓存下来。"""

        @wraps(view)
        def wrapper(*args, **kwargs):
            replay = once()
            if replay is not None:
                return replay
            if not g.get("idem"):
                return view(*args, **kwargs)
            # Reservation, business changes, outbox and saved response commit together.
            with g.db:
                res = app.make_response(view(*args, **kwargs))
                if 200 <= res.status_code < 300:
                    idempotency.finish(
                        g.db, g.idem, res.status_code, res.get_json(silent=True) or {}
                    )
                    res.headers["Idempotent-Key"] = "1"
                else:
                    g.db.rollback()
                return res

        return wrapper

    @app.get("/api/session")
    def info():
        if not g.user:
            return jsonify(user=None, demo=DEMO if demo else [])
        return jsonify(
            user=dict(g.user),
            demo=demo,
            projects=[dict(r) for r in g.db.execute("SELECT id,name FROM projects ORDER BY id")],
            users=users(),
            cluster=cluster.enabled(),
            ai=assistant.available(),
            types=TYPES,
            modules=list(BOOK),
            states=STATES,
            priorities=PRIORITIES,
        )

    @app.get("/api/cluster")
    def monitor():
        require_admin()
        if not cluster.enabled():
            abort(404)
        return jsonify(cluster.status(g.db))

    @app.post("/api/login")
    def login():
        u = g.db.execute(
            "SELECT * FROM users WHERE login=?", (string("login", 40),)
        ).fetchone()
        if (
            not u
            or u["role"] not in ROLES
            or not check_password_hash(u["password"], string("password", 128))
        ):
            abort(401, "账号或密码错误")
        if "role" in g.data and g.data["role"] != u["role"]:
            abort(403, "所选身份与账号不符，请切换登录身份")
        session.clear()
        session["id"] = u["id"]
        return jsonify(ok=True)

    @app.post("/api/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)

    @app.post("/api/projects")
    def project():
        require_admin()
        try:
            with g.db:
                i = insert_id(g.db,
                    "INSERT INTO projects(name) VALUES(?)", (string("name", 48),)
                )
        except sqlite3.IntegrityError:
            abort(409, "项目名已存在")
        return jsonify(id=i), 201

    @app.route("/api/projects/<int:p>/<op>", methods=["GET", "POST"])
    def collection(p, op):
        if not g.db.execute("SELECT 1 FROM projects WHERE id=?", (p,)).fetchone():
            abort(404, "项目不存在")
        if request.method == "GET":
            if op == "release":
                require_admin()
                return jsonify(assistant.overview(history(p)))
            if op == "issues":
                if cluster.enabled():
                    return jsonify(cluster.summaries(g.db, p, g.user, lambda: history(p, summary=True)))
                return jsonify(history(p, summary=True))
            if op == "events":
                require_admin()
                return jsonify(
                    [
                        dict(r)
                        for r in g.db.execute(
                            "SELECT e.*,i.title FROM events e JOIN issues i ON i.id=e.issue WHERE project=? ORDER BY e.created DESC,e.id DESC LIMIT 200",
                            (p,),
                        )
                    ]
                )
            if op == "outbox":
                require_admin()
                return jsonify(
                    pending=outbox.pending(g.db, 50, project=p),
                    dead=outbox.dead(g.db, 50, project=p),
                    stats=outbox.stats(g.db, project=p),
                )
        elif op == "ask":
            question = string("question", 500)
            focus = g.data.get("focus")
            if focus is not None and type(focus) != int:
                abort(400, "编号格式有误")
            previous = string("previous", 500, False)
            result = assistant.lookup(question, history(p), g.user, users(), focus)
            if g.data.get("deep") is True and result["source"] not in (
                "未找到",
                "权限说明",
                "身份与权限",
            ):
                result["suggestion"], result["warning"] = assistant.generate(
                    question, result, previous, g.user["role"]
                )
            return jsonify(result)
        elif op == "import":
            require_admin()
            repo = string("repo", 160).lower()
            if not re.fullmatch(r"[a-z0-9-]+/[a-z0-9_.-]+", repo) or repo.split("/")[
                1
            ] in (".", ".."):
                abort(400, "请使用 owner/repo 格式")
            if "items" in g.data:
                items = g.data["items"]
                if not isinstance(items, list) or len(items) > 30:
                    abort(400, "请上传最多 30 条的 JSON 数组")
                rows = []
                for item in items:
                    if not isinstance(item, dict):
                        abort(400, "每条记录必须是对象")
                    if "pull_request" in item or item.get("state", "open") != "open":
                        continue
                    num = item.get("number")
                    title = item.get("title")
                    body = item.get("body")
                    if (
                        type(num) != int
                        or num <= 0
                        or not isinstance(title, str)
                        or not title.strip()
                        or (body is not None and not isinstance(body, str))
                    ):
                        abort(
                            400,
                            "每条记录须含正整数 number、非空 title，可选字符串 body",
                        )
                    rows.append((str(num), title.strip()[:160], (body or "")[:10000]))
            else:
                rows = load_github(repo)
            with g.db:
                if cluster.enabled():
                    g.db.execute("SELECT id FROM projects WHERE id=? FOR UPDATE", (p,))
                else:
                    g.db.execute("BEGIN IMMEDIATE")
                prior = history(p)
                existing = {r["source"] for r in prior}
                count = 0
                for num, title, body in rows:
                    src = f"https://github.com/{repo}/issues/{num}"
                    if src in existing:
                        continue
                    insert(g.db, p, g.user["id"], title, body, prior, src)
                    existing.add(src)
                    count += 1
            return jsonify(count=count, skipped=len(rows) - count)
        elif op == "dispatch":
            require_admin()
            return jsonify(outbox.dispatch(g.db, outbox.default_handler, 50, project=p))
        elif op == "requeue":
            require_admin()
            ids = g.data.get("ids")
            if "ids" in g.data and (
                not isinstance(ids, list) or len(ids) > 500
                or any(type(x) != int or not 0 < x < 2**63 for x in ids)
            ):
                abort(400, "ids 须为最多 500 个正整数的数组")
            return jsonify(requeued=outbox.requeue(g.db, ids, project=p))
        elif op == "issues":
            return create_issue(p)
        elif op == "preview":
            return jsonify(
                analyse(
                    string("title", 160),
                    string("body", 10000, False),
                    history(p),
                )
            )
        abort(404)

    def write_scope():
        # The outer idempotency wrapper owns the transaction for keyed writes.
        return nullcontext() if g.get("idem") else g.db

    @idempotent
    def create_issue(p):
        """建单：同一个 Idempotency-Key 重试只会建出一张工单、一条消息。"""
        title = string("title", 160)
        body = string("body", 10000, False)
        prior = history(p)
        with write_scope():
            i = insert(g.db, p, g.user["id"], title, body, prior)
        return jsonify(id=i), 201

    @app.route("/api/issues/<int:i>", methods=["GET", "POST"])
    @idempotent
    def item(i):
        row = issue(i)
        if request.method == "POST":
            if type(g.data.get("version")) != int:
                abort(400, "缺少工单版本")
            with write_scope():
                transition(row)
            row = issue(i)
        prior = history(row["project"], i)
        row.update(
            prediction=json.loads(row["prediction"]),
            checked=json.loads(row["checked"]),
            tasks=guide(row["kind"], row["module"]),
            recommend=(
                suggest(users(), prior, row["module"])
                if g.user["role"] == ADMIN
                else None
            ),
            related=similar(row["title"], row["body"], prior),
            events=[
                dict(r)
                for r in g.db.execute(
                    "SELECT * FROM events WHERE issue=? ORDER BY id DESC", (i,)
                )
            ],
        )
        row["snapshots"] = [dict(r) for r in g.db.execute(
            "SELECT id,number,label,state,bytes_count FROM snapshots WHERE issue=? "
            "AND (author=? OR ?=1 OR state='released') ORDER BY number DESC",
            (i, g.user["id"], int(g.user["role"] == ADMIN)))]
        # Historic decisions may cite an issue to which the assignee has no access.
        if g.user["role"] != ADMIN:
            pred = row["prediction"]
            pred["evidence"] = [
                re.sub(r"参考已分诊 #\d+", "参考历史分诊", e) for e in pred["evidence"]
            ]
        return jsonify(row)

    return app
