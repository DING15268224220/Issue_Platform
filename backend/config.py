"""集群共享配置：固定的会话密钥与内部调用密钥。

单进程时代 SECRET_KEY 用 secrets.token_bytes(32) 每次启动随机，这在多实例下有两个后果：
重启后所有人都被踢下线，两个实例的 session 互相解不开（cookie 签名不同）。这里把密钥
落到 data/ 下（首次生成，之后复用），并用环境变量留出覆盖入口，方便容器部署。
"""

import os
import secrets
from pathlib import Path


def _load(path, env, bits=32):
    value = os.environ.get(env, "").strip()
    if value:
        return value.encode()
    target = Path(path)
    if target.is_file():
        saved = target.read_text(encoding="utf-8").strip()
        if saved:
            return saved.encode()
    raw = secrets.token_hex(bits)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(raw, encoding="utf-8")
    try:  # 仅本机账号可读；Windows 上 chmod 语义有限，失败不影响运行
        target.chmod(0o600)
    except OSError:
        pass
    return raw.encode()


def session_key(database):
    """浏览器 cookie 的签名密钥，网关与所有实例共用同一份。"""
    return _load(Path(database).parent / "session.key", "TRACEKIT_SECRET")


def internal_key(database):
    """网关 → Issue 服务的内部签名密钥，不放进 cookie，也不出现在前端。"""
    return _load(Path(database).parent / "service.key", "TRACEKIT_SERVICE_SECRET")


def instances(database):
    """Issue 服务实例地址，逗号分隔，留空表示不起集群（单进程模式）。"""
    raw = os.environ.get("TRACEKIT_ISSUES", "").strip()
    if raw:
        return [x.strip().rstrip("/") for x in raw.split(",") if x.strip()]
    return []
