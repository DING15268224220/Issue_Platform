"""Transactional Outbox：把「业务变更」和「待投递消息」放在同一个事务里落库。

分布式改造后，工单变更需要通知检索服务、AI 服务或通知服务。如果先改库再发消息，
两步之间可能失败：库改了消息没发（下游永远不知道），或消息发了事务回滚（下游收到脏数据）。
本模块的做法是：记录消息只写本地表，和业务变更一起提交；由独立的 worker 按 id 顺序
投递（至少一次），消费端用 key 去重，从而做到「最终一致 + 幂等」。

幂等键由 (aggregate, aggregate_id, version, action) 组成，和 events 表的幂等键口径一致：
同一次状态推进即使重试，也只会有一条消息、一条活动记录。

可靠投递：单条失败按尝试次数指数退避（2/4/8/16/32 秒）后再重试，不再下一轮立刻重打
下游；累计失败到上限后转入 dead（死信），保留错误信息等人工排查，可通过 requeue 重置。
"""

import json
import logging
import time

log = logging.getLogger("tracekit.outbox")

MAX_ATTEMPTS = 5
BACKOFF = (2, 4, 8, 16, 32, 60)


def backoff(attempts):
    """第 n 次失败后的等待秒数，指数退避并封顶 60 秒。"""
    if attempts <= 0:
        return 0
    return BACKOFF[min(attempts, len(BACKOFF)) - 1]


def record(db, aggregate, key, version, action, payload=None):
    """在业务事务内写入一条待投递消息；与业务变更同提交、同回滚。"""
    from .storage import insert_id
    if getattr(db, "postgres", False):
        db.execute("UPDATE projects SET revision=revision+1 WHERE id=?", (payload["project"],))
    return insert_id(db,
        """INSERT INTO outbox(
               aggregate,aggregate_id,version,action,payload,status,attempts,visible_at,created)
           VALUES(?,?,?,?,?,'pending',0,0,?)""",
        (
            aggregate,
            key,
            version,
            action,
            json.dumps(payload or {}, ensure_ascii=False),
            int(time.time()),
        ),
    )


def key_of(row):
    """同一条业务变更的稳定标识，用于消费端去重。"""
    return "{aggregate}:{aggregate_id}:{version}:{action}".format(**dict(row))


def _scope(project):
    # Workers handle all projects. Manual operations follow the project in the URL.
    if project is None:
        return "", ()
    return (" AND aggregate='issue' AND aggregate_id IN "
            "(SELECT id FROM issues WHERE project=?)", (project,))


def pending(db, limit=50, *, project=None):
    clause, args = _scope(project)
    return [
        dict(r)
        for r in db.execute(
            "SELECT * FROM outbox WHERE status='pending'" + clause + " ORDER BY id LIMIT ?", (*args, limit)
        )
    ]


def due(db, limit=50, max_attempts=MAX_ATTEMPTS, now=None, *, project=None):
    clause, args = _scope(project)
    now = int(now if now is not None else time.time())
    return [
        dict(r)
        for r in db.execute(
            "SELECT * FROM outbox WHERE status='pending' AND attempts<? AND visible_at<=? "
            + clause + " ORDER BY id LIMIT ?",
            (max_attempts, now, *args, limit),
        )
    ]


def dead(db, limit=50, *, project=None):
    clause, args = _scope(project)
    return [
        dict(r)
        for r in db.execute(
            "SELECT * FROM outbox WHERE status='dead'" + clause + " ORDER BY id DESC LIMIT ?", (*args, limit)
        )
    ]


def stats(db, *, project=None):
    clause, args = _scope(project)
    rows = db.execute("SELECT status,COUNT(*) AS n FROM outbox WHERE 1=1"
                      + clause + " GROUP BY status", args).fetchall()
    out = {"pending": 0, "sent": 0, "dead": 0}
    for r in rows:
        out[r["status"]] = r["n"]
    return out


def default_handler(row):
    """Docker 模式把工单事件写入对象存储，单机模式记录日志。"""
    from . import cluster
    if cluster.enabled():
        cluster.archive(row)
    log.info("consume %s", key_of(row))


def claim(db, limit, max_attempts, now, project=None):
    if not getattr(db, "postgres", False):
        yield from due(db, limit, max_attempts, now, project=project)
        return
    clause, args = _scope(project)
    # Keep the row locked until dispatch commits the individual outcome.
    for _ in range(limit):
        row = db.execute(
            "SELECT * FROM outbox WHERE status='pending' AND attempts<? AND visible_at<=? "
            + clause + " ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED", (max_attempts, now, *args)
        ).fetchone()
        if not row:
            db.commit()
            return
        yield dict(row)


def dispatch(db, handler=None, limit=50, max_attempts=MAX_ATTEMPTS, now=None, *, project=None):
    """按 id 顺序投递到期的待发送消息，返回本次投递统计。

    - handler 抛异常：累计 attempts，按 backoff 推迟 visible_at，下一轮退避后再试；
    - 累计 attempts 达到 max_attempts：转 dead（死信），不再自动重试；
    - 同一个 key 已经消费过：跳过 handler，仍标记 sent，保证「至少一次」下结果正确。
    """
    handler = handler or default_handler
    now = int(now if now is not None else time.time())
    sent = skipped = failed = dead_count = 0
    for row in claim(db, limit, max_attempts, now, project):
        key = key_of(row)
        try:
            if db.execute("SELECT 1 FROM consumed WHERE key=?", (key,)).fetchone():
                skipped += 1
            else:
                handler(row)
                db.execute(
                    "INSERT INTO consumed(key,created) VALUES(?,?) ON CONFLICT DO NOTHING",
                    (key, now),
                )
                sent += 1
            db.execute(
                "UPDATE outbox SET status='sent',sent=?,error='',visible_at=0 WHERE id=?",
                (now, row["id"]),
            )
            if getattr(db, "postgres", False):
                from . import cluster
                cluster.heartbeat(db, 1)
            db.commit()
        except Exception as exc:  # 单条失败不阻塞整批，交给下一轮重试
            if getattr(db, "postgres", False):
                # A storage failure must not release the claim before updating attempts.
                # A DB error aborts the transaction and the worker restarts safely.
                if db.transaction_failed():
                    db.rollback()
                    raise
            else:
                db.rollback()
            tries = row["attempts"] + 1
            if tries >= max_attempts:
                db.execute(
                    "UPDATE outbox SET status='dead',attempts=?,error=?,visible_at=0 WHERE id=?",
                    (tries, str(exc)[:300], row["id"]),
                )
                dead_count += 1
                log.warning("outbox %s -> dead after %s tries", row["id"], tries)
            else:
                db.execute(
                    "UPDATE outbox SET attempts=?,error=?,visible_at=? WHERE id=?",
                    (
                        tries,
                        str(exc)[:300],
                        now + backoff(tries),
                        row["id"],
                    ),
                )
                failed += 1
            db.commit()
    return dict(sent=sent, skipped=skipped, failed=failed, dead=dead_count)


def requeue(db, ids=None, *, project=None):
    """把死信重新放回待投递：重置次数与错误、立刻可见，投递给下一轮 worker。"""
    sql = "UPDATE outbox SET status='pending',attempts=0,error='',visible_at=0 WHERE status='dead'"
    clause, params = _scope(project)
    sql += clause
    if ids == []:
        return 0
    if ids:
        sql += " AND id IN (%s)" % ",".join("?" * len(ids))
        params += tuple(ids)
    cur = db.execute(sql, params)
    db.commit()
    return cur.rowcount
