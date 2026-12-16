"""Shared access policy for API, project retrieval, and assistant."""

ADMIN = "平台管理者"
MEMBER = "普通用户"
ROLES = (MEMBER, ADMIN)


def issue_scope(user):
    """SQL predicate and bound parameters for the authenticated user's issues."""
    if user["role"] == ADMIN:
        return "1=1", ()
    return "(author=? OR owner=?)", (user["id"], user["id"])


def mine(row, user):
    if user["role"] == ADMIN:
        return row["state"] in ("待分诊", "待验证")
    return row["owner"] == user["id"] and row["state"] in ("待处理", "处理中")
