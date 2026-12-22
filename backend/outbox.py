"""Transactional Outbox：把「业务变更」和「待投递消息」放在同一个事务里落库。

分布式改造后，工单变更需要通知检索服务、AI 服务或通知服务。如果先改库再发消息，
两步之间可能失败：库改了消息没发（下游永远不知道），或消息发了事务回滚（下游收到脏数据）。
本模块的做法是：记录消息只写本地表，和业务变更一起提交；由独立的 worker 按 id 顺序
投递（至少一次），消费端用 key 去重，从而做到「最终一致 + 幂等」。

幂等键由 (aggregate, aggregate_id, version, action) 组成，和 events 表的幂等键口径一致：
同一次状态推进即使重试，也只会有一条消息、一条活动记录。
"""

import json
import logging
import time

log = logging.getLogger("tracekit.outbox")


def record(db, aggregate, key, version, action, payload=None):
    """在业务事务内写入一条待投递消息；与业务变更同提交、同回滚。"""
    cur = db.execute(
        """INSERT OR IGNORE INTO outbox(
               aggregate,aggregate_id,version,action,payload,status,attempts,created)
           VALUES(?,?,?,?,?,'pending',0,?)""",
        (
            aggregate,
            key,
            version,
            action,
            json.dumps(payload or {}, ensure_ascii=False),
            int(time.time()),
        ),
    )
    return cur.lastrowid


def key_of(row):
    """同一条业务变更的稳定标识，用于消费端去重。"""
    return "{aggregate}:{aggregate_id}:{version}:{action}".format(**dict(row))


def pending(db, limit=50):
    return [
        dict(r)
        for r in db.execute(
            "SELECT * FROM outbox WHERE status='pending' ORDER BY id LIMIT ?", (limit,)
        )
    ]


def stats(db):
    rows = db.execute("SELECT status,COUNT(*) AS n FROM outbox GROUP BY status").fetchall()
    out = {"pending": 0, "sent": 0}
    for r in rows:
        out[r["status"]] = r["n"]
    return out


def default_handler(row):
    """演示用的默认消费者：只记录日志，真实部署可替换成索引刷新或通知投递。"""
    log.info("consume %s", key_of(row))


def dispatch(db, handler=None, limit=50):
    """按 id 顺序投递待发送消息，返回本次投递统计。

    - handler 抛异常：保留 pending，累计 attempts 并记录 error，下一轮重试；
    - 同一个 key 已经消费过：跳过 handler，仍标记 sent，保证「至少一次」下结果正确。
    """
    handler = handler or default_handler
    sent = skipped = failed = 0
    rows = db.execute(
        "SELECT * FROM outbox WHERE status='pending' ORDER BY id LIMIT ?", (limit,)
    ).fetchall()
    for raw in rows:
        row = dict(raw)
        key = key_of(row)
        try:
            if db.execute("SELECT 1 FROM consumed WHERE key=?", (key,)).fetchone():
                skipped += 1
            else:
                handler(row)
                db.execute(
                    "INSERT OR IGNORE INTO consumed(key,created) VALUES(?,?)",
                    (key, int(time.time())),
                )
                sent += 1
            db.execute(
                "UPDATE outbox SET status='sent',sent=?,error='' WHERE id=?",
                (int(time.time()), row["id"]),
            )
            db.commit()
        except Exception as exc:  # 单条失败不阻塞整批，交给下一轮重试
            try:
                db.rollback()
            except Exception:
                pass
            db.execute(
                "UPDATE outbox SET attempts=attempts+1,error=? WHERE id=?",
                (str(exc)[:300], row["id"]),
            )
            db.commit()
            failed += 1
    return dict(sent=sent, skipped=skipped, failed=failed)
