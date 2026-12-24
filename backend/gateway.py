"""API 网关：唯一对外端口。

职责被刻意切成四件小事，方便它自己横向扩容：
1. 登录与退出：只有网关读写 cookie 会话，Issue 实例完全无状态；
2. 静态页面：前端仍打同源 /api/*，所以页面代码一行没改；
3. 身份交接：把登录用户签成带时间戳的头（见 handoff），路径不同、过期或篡改都会被实例拒绝；
4. 反向代理：按轮询把请求分到各实例，实例连不上自动换下一个，响应头 X-Served-By 标出实际处理者，
   X-Request-Id 由网关生成并贯穿日志与错误信息，便于定位是哪一个实例出的问题。
"""

import itertools
import re
import time

import requests
from flask import abort, g, jsonify, request, session
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash

from . import config, handoff
from .web import web_app
from .roles import ROLES
from .storage import connect

TIMEOUT = 10


def internal_request(method, url, **kwargs):
    # A machine-wide proxy must never receive local gateway traffic.
    with requests.Session() as client:
        client.trust_env = False
        return client.request(method, url, **kwargs)


def create_gateway(path, issues, *, secret=None, demo=True, name="gateway"):
    app = web_app(__name__)
    app.config.update(
        SECRET_KEY=secret or config.session_key(path),
        SESSION_COOKIE_NAME="tracekit_gateway" if demo else "tracekit_gateway_team",
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_HTTPONLY=True,
        MAX_CONTENT_LENGTH=34 * 1024 * 1024,
        DATABASE=str(path),
        ISSUES=[x.rstrip("/") for x in issues],
        INTERNAL=config.internal_key(path),
        NAME=name,
    )
    order = itertools.count()

    @app.errorhandler(HTTPException)
    def error(e):
        body = dict(error=e.description)
        if g.get("trace"):
            body["trace"] = g.trace
        return jsonify(body), e.code

    @app.before_request
    def guard():
        if not request.path.startswith("/api/"):
            return
        g.trace = request.headers.get("X-Request-Id") or "%012x" % (
            time.time_ns() & 0xFFFFFFFFFFFF
        )
        if request.method == "POST":
            if request.is_json and (request.content_length or 0) > 150000:
                abort(413, "请求过大")
            if request.headers.get("X-TraceKit") != "1" or not (
                request.is_json or (request.path.endswith("/versions") and request.mimetype == "multipart/form-data")
            ):
                abort(400, "请求格式有误")

    @app.after_request
    def secure(res):
        res.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
        res.headers["X-Content-Type-Options"] = "nosniff"
        res.headers["X-Frame-Options"] = "DENY"
        if request.path.startswith("/api/"):
            res.headers["Cache-Control"] = "no-store"
            res.headers["X-Request-Id"] = g.get("trace", "")
        return res

    @app.post("/api/login")
    def login():
        data = request.get_json()
        if not isinstance(data, dict):
            abort(400, "需要 JSON 对象")
        name_in, password = data.get("login"), data.get("password")
        if not isinstance(name_in, str) or not 0 < len(name_in.strip()) <= 40:
            abort(400, "账号格式有误")
        if not isinstance(password, str) or not 0 < len(password.strip()) <= 128:
            abort(400, "密码格式有误")
        name_in = name_in.strip()
        db = connect(app.config["DATABASE"])
        try:
            row = db.execute("SELECT * FROM users WHERE login=?", (name_in,)).fetchone()
        finally:
            db.close()
        if (
            not row
            or row["role"] not in ROLES
            or not check_password_hash(row["password"], password.strip())
        ):
            abort(401, "账号或密码错误")
        if "role" in data and data["role"] != row["role"]:
            abort(403, "所选身份与账号不符，请切换登录身份")
        session.clear()
        session["id"] = row["id"]
        return jsonify(ok=True)

    @app.post("/api/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)

    def relay(me):
        """把当前请求连同签名身份转发到某个实例；某台不可用就换下一台。"""
        if not app.config["ISSUES"]:
            return jsonify(error="未配置 Issue 服务实例", trace=g.trace), 503
        query = request.query_string.decode()
        target = request.path + (("?" + query) if query else "")
        headers = {"X-TraceKit": "1", "X-Request-Id": g.trace}
        if request.headers.get("Content-Type"):
            headers["Content-Type"] = request.headers["Content-Type"]
        if request.headers.get("Idempotency-Key"):
            headers["Idempotency-Key"] = request.headers["Idempotency-Key"]
        if me:
            body, sign = handoff.encode(
                app.config["INTERNAL"], me["id"], me["role"], request.path
            )
            headers[handoff.ACTOR] = body
            headers[handoff.SIGN] = sign
        keyed_write = bool(headers.get("Idempotency-Key")) and re.fullmatch(
            r"/api/(?:projects/[0-9]+/issues|issues/[0-9]+)", request.path
        )
        payload = request.get_data()
        start = next(order) % len(app.config["ISSUES"])
        failed = []
        for step in range(len(app.config["ISSUES"])):
            base = app.config["ISSUES"][(start + step) % len(app.config["ISSUES"])]
            try:
                res = internal_request(
                    request.method,
                    base + target,
                    data=payload,
                    headers=headers,
                    timeout=115 if "/versions" in request.path else TIMEOUT,
                    allow_redirects=False,
                )
            except requests.RequestException as exc:
                # A lost response does not tell us whether the write committed.
                if request.method == "POST" and not keyed_write:
                    return jsonify(error="连接中断，请刷新确认操作结果后再试", trace=g.trace), 502
                failed.append("%s(%s)" % (base, exc.__class__.__name__))
                continue
            out = app.response_class(
                res.content,
                status=res.status_code,
                content_type=res.headers.get("Content-Type", "application/json"),
            )
            out.headers["X-Served-By"] = base
            out.headers["X-Request-Id"] = g.trace
            for extra in ("Idempotent-Replay", "Idempotent-Key", "Content-Disposition"):
                if res.headers.get(extra):
                    out.headers[extra] = res.headers[extra]
            return out
        app.logger.warning("all issue instances failed: %s", failed)
        return (
            jsonify(
                error="Issue 服务暂不可用，请稍后重试",
                trace=g.trace,
                instances=failed,
            ),
            502,
        )

    @app.route("/api/<path:rest>", methods=["GET", "POST"])
    def proxy(rest):
        uid = session.get("id")
        db = connect(app.config["DATABASE"])
        try:
            me = (
                db.execute("SELECT id,role FROM users WHERE id=?", (uid,)).fetchone()
                if uid
                else None
            )
        finally:
            db.close()
        if uid and not me:  # 账号被删除或库被重建
            session.clear()
        # 未登录也放行 /api/session：前端靠它判断是否需要显示登录页
        if not me and request.path != "/api/session":
            abort(401, "请先登录")
        return relay(me)

    @app.get("/healthz")
    def health():
        rows = []
        for base in app.config["ISSUES"]:
            try:
                res = internal_request("GET", base + "/healthz", timeout=3)
                rows.append(
                    dict(
                        url=base,
                        ok=res.ok,
                        detail=res.json() if res.ok else res.status_code,
                    )
                )
            except requests.RequestException as exc:
                rows.append(dict(url=base, ok=False, detail=exc.__class__.__name__))
        ok = bool(rows) and all(x["ok"] for x in rows)
        return jsonify(ok=ok, gateway=app.config["NAME"], instances=rows), (
            200 if ok else 503
        )

    return app
