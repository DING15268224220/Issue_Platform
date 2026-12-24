"""接口层幂等：同一个 Idempotency-Key 重试只执行一次，后续请求回放第一次的结果。

为什么 outbox 不够：outbox 保证「一次业务变更 → 一条消息」，但挡不住客户端、网关或
重试中间件在超时后把同一个建单请求再发一遍——那会实实在在建出两张工单，下游也会
收到两条不同版本的消息。这里用 (用户, 路径, 键) 做唯一约束：
第一次请求先占位，成功后把状态码和响应体存下来；同一个键再来直接回放，不再执行业务。

占位行有「status=0 处理中」状态：并发重试撞上同一个键时不会两个都执行，后到的直接
收到 409，由客户端稍后重试。业务失败（4xx/5xx 或抛异常）会撤销占位，不影响用户改正后
用同一个键重试。
"""

import json
import re
import sqlite3
import time

MAX_LENGTH = 90
FORMAT = re.compile(r"[A-Za-z0-9._:~-]{1,%d}\Z" % MAX_LENGTH)
KEEP = 24 * 3600


class InFlight(Exception):
    """同一个键的上一次请求还在处理中。"""


def key_of(actor, path, value):
    """把用户、接口路径和客户端给的键拼成唯一键，避免不同接口互相撞键。"""
    value = (value or "").strip()
    if not FORMAT.match(value):
        raise ValueError("Idempotency-Key 只能由 1-90 位字母、数字或 . _ : ~ - 组成")
    return "%s:%s:%s" % (actor, path, value)


def begin(db, key, actor, path):
    """占位并返回已完成的结果；首次请求返回 None，重复请求尚未完成时抛 InFlight。"""
    row = db.execute(
        "SELECT status,body FROM idempotency WHERE key=?", (key,)
    ).fetchone()
    if row:
        if row["status"] == 0:
            raise InFlight(key)
        return dict(status=row["status"], body=json.loads(row["body"] or "{}"))
    try:
        db.execute(
            "INSERT INTO idempotency(key,actor,path,status,body,created) VALUES(?,?,?,0,'',?)",
            (key, actor, path, int(time.time())),
        )
        # PostgreSQL keeps the reservation, business write and replay in one transaction.
        if not getattr(db, "postgres", False):
            db.commit()
    except sqlite3.IntegrityError:  # 并发抢占同一个键，交给对方处理
        db.rollback()
        raise InFlight(key)
    return None


def finish(db, key, status, body):
    """把成功的结果写回占位行，供后续重试回放。"""
    db.execute(
        "UPDATE idempotency SET status=?,body=? WHERE key=?",
        (int(status), json.dumps(body, ensure_ascii=False), key),
    )
    db.commit()


def drop(db, key):
    """撤销占位（业务失败或异常），允许客户端用同一个键重试。"""
    if getattr(db, "postgres", False):
        db.rollback()
        return
    db.execute("DELETE FROM idempotency WHERE key=? AND status=0", (key,))
    db.commit()


def sweep(db, keep=KEEP):
    """清理过期记录，避免幂等表无限增长；24 小时足够覆盖一次重试窗口。"""
    cur = db.execute(
        "DELETE FROM idempotency WHERE created<?", (int(time.time()) - keep,)
    )
    db.commit()
    return cur.rowcount
