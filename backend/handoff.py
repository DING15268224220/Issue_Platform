"""网关 → Issue 服务的身份交接。

网关持有 cookie 会话，Issue 服务却是无状态的：它不读 cookie，只认网关签好的身份头。
这样任何实例都能处理任何请求，横向扩容不需要做 session 共享；直连实例端口也进不来，
因为拿不到内部密钥。

签名覆盖「身份 + 请求路径 + 时间戳」：换个路径重放同一个头无效，60 秒后过期。
"""

import base64
import hashlib
import hmac
import json
import time

ACTOR = "X-TraceKit-Actor"
SIGN = "X-TraceKit-Sign"
TTL = 60


def _key(secret):
    return secret.encode() if isinstance(secret, str) else secret


def _sign(secret, body, path):
    msg = ("%s.%s" % (body, path)).encode()
    return hmac.new(_key(secret), msg, hashlib.sha256).hexdigest()


def encode(secret, uid, role, path, now=None):
    """生成身份头与签名，供网关随每次转发带上。"""
    stamp = int(now if now is not None else time.time())
    raw = json.dumps(
        {"id": uid, "role": role, "ts": stamp}, separators=(",", ":"), ensure_ascii=False
    )
    body = base64.urlsafe_b64encode(raw.encode()).decode()
    return body, _sign(secret, body, path)


def decode(secret, body, signature, path, ttl=TTL, now=None):
    """校验并解出身份；签名不符、格式坏或过期都返回 None。"""
    if not body or not signature:
        return None
    if not hmac.compare_digest(_sign(secret, body, path), signature):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(body.encode()))
    except Exception:
        return None
    if type(data.get("id")) != int or not isinstance(data.get("role"), str):
        return None
    stamp = int(now if now is not None else time.time())
    if abs(stamp - int(data.get("ts", 0))) > ttl:
        return None
    return data
