"""Runtime services for the Docker deployment. SQLite needs no extra packages."""
import io
import json
import os
import time
from functools import lru_cache

import requests

BUCKET = "tracekit-events"
NODE = os.environ.get("NODE_NAME", "")


def enabled():
    return os.environ.get("TRACEKIT_CLUSTER") == "1"


@lru_cache
def store():
    import urllib3
    from minio import Minio
    pool = urllib3.PoolManager(timeout=urllib3.Timeout(connect=1, read=2), retries=False)
    return Minio("storage:9000", access_key="tracekit", secret_key=os.environ["S3_SECRET"],
                 secure=False, region="us-east-1", http_client=pool)


def initialize():
    from .storage import initialize as init_db
    init_db("postgresql", True)
    for attempt in range(30):
        try:
            if not store().bucket_exists(BUCKET):
                store().make_bucket(BUCKET)
            return
        except Exception:
            if attempt == 29:
                raise
            time.sleep(2)


def archive(row):
    payload = json.loads(row["payload"])
    path = f'projects/{payload["project"]}/issues/{row["aggregate_id"]}/{row["version"]}.json'
    data = json.dumps(dict(action=row["action"], version=row["version"],
                           created=row["created"], payload=payload),
                      ensure_ascii=False).encode()
    store().put_object(BUCKET, path, io.BytesIO(data), len(data), content_type="application/json")


@lru_cache
def cache():
    from redis import Redis
    return Redis(host="cache", socket_connect_timeout=0.3, socket_timeout=0.3)


def summaries(db, project, user, load):
    from redis.exceptions import RedisError
    rev = db.execute("SELECT revision FROM projects WHERE id=?", (project,)).fetchone()[0]
    key = f'list:{project}:{rev}:{user["role"]}:{user["id"]}'
    try:
        hit = cache().get(key)
        if hit is not None:
            cache().incr("hits")
            return json.loads(hit)
        cache().incr("misses")
    except RedisError:
        return load()
    rows = load()
    try:
        cache().setex(key, 60, json.dumps(rows, ensure_ascii=False))
    except RedisError:
        pass
    return rows


def heartbeat(db, delivered=0):
    if NODE.startswith("worker"):
        db.execute("""INSERT INTO workers(name,heartbeat,delivered) VALUES(?,?,?)
                   ON CONFLICT(name) DO UPDATE SET heartbeat=excluded.heartbeat,
                   delivered=workers.delivered+excluded.delivered""",
                   (NODE, int(time.time()), delivered))


def worker_alive():
    from .storage import connect
    db = connect("postgresql")
    try:
        return bool(db.execute("SELECT 1 FROM workers WHERE name=? AND heartbeat>?",
                               (NODE, int(time.time()) - 10)).fetchone())
    finally:
        db.close()


def status(db):
    from redis.exceptions import RedisError
    from .outbox import stats
    web = []
    for node in ("web1", "web2"):
        try:
            ok = node == NODE or requests.get(f"http://{node}:5090/healthz", timeout=1).ok
        except requests.RequestException:
            ok = False
        web.append(dict(name=node, online=ok))
    now = int(time.time())
    records = {r["name"]: dict(r) for r in db.execute("SELECT * FROM workers")}
    workers = []
    for node in ("worker1", "worker2"):
        row = records.get(node, dict(name=node, heartbeat=0, delivered=0))
        workers.append(dict(row, online=row["heartbeat"] > now - 10))
    try:
        hits, misses = cache().mget("hits", "misses")
        redis = dict(online=True, hits=int(hits or 0), misses=int(misses or 0))
    except RedisError:
        redis = dict(online=False)
    try:
        storage = store().bucket_exists(BUCKET)
    except Exception:
        storage = False
    return dict(web=web, workers=workers, current=NODE, redis=redis, storage=storage,
                queue=stats(db), checked=now, database="PostgreSQL")
