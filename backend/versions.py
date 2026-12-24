"""Immutable project archives and the issue review lifecycle."""
import difflib
import hashlib
import io
import json
import zipfile

from flask import Blueprint, abort, g, jsonify, request, send_file

from . import cluster
from .roles import ADMIN
from .source_archive import LIMIT, fetch_remote, pack, read_zip, remote_address
from .storage import insert_id, now

bp = Blueprint("versions", __name__, url_prefix="/api/projects/<int:p>/versions")
FIELDS = """s.id,s.number,s.label,s.note,s.created,s.state,s.released,s.parent,s.source,
s.ref,s.commit_id,s.digest,s.bytes_count,s.file_count,s.author,s.publisher,
CASE WHEN i.author=? OR i.owner=? OR ?=1 THEN s.issue ELSE NULL END AS issue"""
ACCESS = """ FROM snapshots s LEFT JOIN issues i ON i.id=s.issue
 WHERE s.project=? AND (s.state='released' OR s.author=? OR ?=1)"""


def admin():
    return g.user["role"] == ADMIN


def check_project(p, lock=False):
    pg = getattr(g.db, "postgres", False)
    if lock and not pg:
        g.db.execute("BEGIN IMMEDIATE")
    suffix = " FOR UPDATE" if lock and pg else ""
    if not g.db.execute("SELECT id FROM projects WHERE id=?" + suffix, (p,)).fetchone():
        abort(404, "项目不存在")


def select(p, target=None, manifest=False):
    uid, full = g.user["id"], int(admin())
    sql = "SELECT " + FIELDS + (",s.manifest" if manifest else "") + ACCESS
    args = (uid, uid, full, p, uid, full)
    if target is not None:
        row = g.db.execute(sql + " AND s.id=?", (*args, target)).fetchone()
        if not row:
            abort(404, "找不到此版本或没有权限")
        return dict(row)
    return [dict(r) for r in g.db.execute(sql + " ORDER BY s.number DESC", args)]


def binding(p):
    row = g.db.execute("SELECT * FROM project_sources WHERE project=?", (p,)).fetchone()
    return dict(row) if row else None


def latest(p):
    row = g.db.execute("SELECT id,released,digest FROM snapshots WHERE project=? AND released IS NOT NULL "
                       "ORDER BY released DESC LIMIT 1", (p,)).fetchone()
    return dict(row) if row else dict(id=None, released=0, digest="")


def save_blob(digest, data):
    if cluster.enabled():
        try:
            cluster.store().put_object(cluster.BUCKET, "sources/" + digest + ".zip",
                                       io.BytesIO(data), len(data), content_type="application/zip")
        except Exception:
            abort(503, "版本存储暂不可用，未发布，请重试")
    else:
        g.db.execute("INSERT INTO source_blobs(digest,content) VALUES(?,?) ON CONFLICT DO NOTHING",
                     (digest, data))


def read_blob(digest):
    if cluster.enabled():
        try:
            obj = cluster.store().get_object(cluster.BUCKET, "sources/" + digest + ".zip")
            try:
                data = obj.read(LIMIT + 1)
            finally:
                obj.close()
                obj.release_conn()
        except Exception:
            abort(503, "版本存储暂不可用")
    else:
        row = g.db.execute("SELECT content FROM source_blobs WHERE digest=?", (digest,)).fetchone()
        data = row["content"] if row else b""
    if hashlib.sha256(data).hexdigest() != digest:
        abort(503, "版本文件缺失或校验失败")
    return io.BytesIO(data)


def field(key, length=160):
    value = g.data.get(key, "")
    if not isinstance(value, str) or len(value) > length or "\x00" in value:
        abort(400, f"{key} 字段无效，最多 {length} 字")
    return value.strip()


def from_form():
    archive = request.files.get("archive")
    if archive:
        archive.stream.seek(0, 2)
        size = archive.stream.tell()
        archive.stream.seek(0)
        if size > LIMIT:
            abort(413, "ZIP 超过 32 MiB")
        return read_zip(archive.stream)
    files = request.files.getlist("files")
    names = request.form.getlist("paths")
    if not files or len(files) != len(names):
        abort(400, "请选择完整的 ZIP 或项目文件夹")
    total = 0
    for item in files:
        total += item.stream.seek(0, 2)
        item.stream.seek(0)
    if total > LIMIT:
        abort(413, "文件夹超过 32 MiB")
    return pack((name, 0, 0, lambda: f.stream) for name, f in zip(names, files))


def validate_issue(p, issue):
    if not issue:
        if not admin():
            abort(403, "请关联本人处理中的工单")
        return
    row = g.db.execute("SELECT owner,state FROM issues WHERE project=? AND id=?", (p, issue)).fetchone()
    if not row or row["owner"] != g.user["id"] or row["state"] != "处理中":
        abort(403, "只能上传本人正在处理的工单版本")


@bp.get("")
def history(p):
    check_project(p)
    return jsonify(versions=select(p), latest=latest(p)["id"], remote=binding(p) if admin() else None)


@bp.post("")
def create(p):
    check_project(p)
    action = field("action") or "upload"
    label, note = field("label", 60), field("note", 600)
    raw = g.data.get("issue")
    if raw not in ("", None) and (not str(raw).isdigit() or len(str(raw)) > 15 or not str(raw).isascii()):
        abort(400, "工单编号无效")
    issue = int(raw) if raw else None
    if issue == 0:
        abort(400, "工单编号无效")
    validate_issue(p, issue)
    previous = latest(p)
    remote = binding(p)
    url = ref = sha = ""
    if action == "upload" and request.mimetype == "multipart/form-data":
        data, manifest, skipped = from_form()
    elif action in ("link", "sync") and admin() and not issue:
        if action == "sync":
            if not remote:
                abort(409, "尚未关联仓库")
            url, ref = remote["url"], remote["ref"]
        else:
            ref = field("ref", 120)
            url = remote_address(field("url", 240), ref)
        # End the initial read transaction before the network round trip.
        g.db.commit()
        sha, (data, manifest, skipped) = fetch_remote(url, ref)
    else:
        abort(400, "无效的项目来源")
    digest = hashlib.sha256(data).hexdigest()
    with g.db:
        # Match the issue transition lock order (issue, snapshot, project).
        if issue and getattr(g.db, "postgres", False):
            g.db.execute("SELECT id FROM issues WHERE project=? AND id=? FOR UPDATE", (p, issue))
        check_project(p, lock=True)
        validate_issue(p, issue)
        head = latest(p)
        if head != previous or binding(p) != remote:
            abort(409, "当前版本或仓库已更新，请刷新确认后再试")
        if sha:
            g.db.execute("""INSERT INTO project_sources(project,url,ref,commit_id,pulled)
                       VALUES(?,?,?,?,?) ON CONFLICT(project) DO UPDATE SET url=excluded.url,
                       ref=excluded.ref,commit_id=excluded.commit_id,pulled=excluded.pulled""",
                         (p, url, ref, sha, now()))
            if remote and (url, ref, sha) == (remote["url"], remote["ref"], remote["commit_id"]):
                return jsonify(unchanged=True, skipped=skipped)
        # ZIP entry order can vary between browsers. Compare the sorted file
        # manifest as well as the archive digest, including executable bits.
        if not issue and head["id"] and (head["digest"] == digest or g.db.execute(
            "SELECT 1 FROM snapshots WHERE id=? AND manifest=?", (head["id"], manifest)
        ).fetchone()):
            return jsonify(unchanged=True, skipped=skipped)
        number = g.db.execute("SELECT COALESCE(MAX(number),0)+1 AS n FROM snapshots WHERE project=?",
                              (p,)).fetchone()["n"]
        save_blob(digest, data)
        key = insert_id(g.db, """INSERT INTO snapshots(project,number,author,issue,parent,note,label,
            created,state,released,publisher,source,ref,commit_id,digest,bytes_count,file_count,manifest)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (p, number, g.user["id"], issue, head["id"], note, label, now(),
             "draft" if issue else "released", None if issue else head["released"] + 1,
             None if issue else g.user["id"], url, ref, sha, digest, len(data),
             len(json.loads(manifest)), manifest))
    return jsonify(id=key, number=number, skipped=skipped), 201


@bp.post("/unlink")
def unlink(p):
    if not admin():
        abort(403)
    with g.db:
        check_project(p, lock=True)
        g.db.execute("DELETE FROM project_sources WHERE project=?", (p,))
    return jsonify(ok=True)


@bp.post("/<int:v>/publish")
def publish(p, v):
    if not admin():
        abort(403)
    with g.db:
        # Reopening takes the snapshot lock before updating the project revision.
        if getattr(g.db, "postgres", False):
            g.db.execute("SELECT id FROM snapshots WHERE project=? AND id=? FOR UPDATE", (p, v))
        check_project(p, lock=True)
        head = latest(p)
        version = select(p, v)
        expected = g.data.get("latest")
        if "latest" not in g.data or (expected is not None and type(expected) is not int):
            abort(400, "请提供当前发布版 ID，首次发布传 null")
        if version["state"] != "passed" or expected != head["id"]:
            abort(409, "请先验收修复，或刷新后确认当前版本")
        if version["parent"] != head["id"] and g.data.get("confirmed") is not True:
            abort(409, "基线已变化，请核对差异后确认发布")
        g.db.execute("UPDATE snapshots SET state='released',released=?,publisher=? WHERE id=?",
                     (head["released"] + 1, g.user["id"], v))
    return jsonify(ok=True)


def transition(row, action):
    # Called after the optimistic issue update, in the very same transaction.
    if action == "提交验证":
        v = g.data.get("snapshot")
        if v in (None, ""):
            return ""
        if type(v) is not int or not (0 < v < 2**63):
            abort(400, "请选择有效版本")
        cur = g.db.execute("""UPDATE snapshots SET state='review' WHERE id=? AND project=?
            AND issue=? AND author=? AND state='draft'""", (v, row["project"], row["id"], g.user["id"]))
        if cur.rowcount != 1:
            abort(409, "该版本不属于此任务或已送验")
        n = g.db.execute("SELECT number FROM snapshots WHERE id=?", (v,)).fetchone()["number"]
        return f" · 送验版本 V{n}"
    if action in ("退回", "验证通过", "重新打开"):
        state = "passed" if action == "验证通过" else "returned"
        before = "passed" if action == "重新打开" else "review"
        g.db.execute("UPDATE snapshots SET state=? WHERE issue=? AND state=?", (state, row["id"], before))
    return ""


@bp.get("/<int:v>/download")
def download(p, v):
    version = select(p, v)
    return send_file(read_blob(version["digest"]), as_attachment=True, mimetype="application/zip",
                     download_name=f"project-{p}-v{version['number']}.zip")

def preview(version, name, files):
    if name not in files:
        return []
    if files[name][1] > 64000:
        abort(400, "超过 64 KB，请下载查看")
    with zipfile.ZipFile(read_blob(version["digest"])) as z:
        try:
            text = z.read(name).decode("utf-8")
        except UnicodeDecodeError:
            abort(400, "仅预览 UTF-8 文本，请下载查看")
        if "\x00" in text or len(text.splitlines()) > 1500:
            abort(400, "二进制或超长文件，请下载查看")
        return text.splitlines(keepends=True)


@bp.get("/<int:v>/compare")
def compare(p, v):
    ver = select(p, v, True)
    base = request.args.get("base", ver["parent"], type=int)
    other = select(p, base, True) if base else None
    old = json.loads(other["manifest"]) if other else {}
    new = json.loads(ver["manifest"])
    name = request.args.get("file")
    if name is not None:
        if name not in old and name not in new:
            abort(404)
        before, after = preview(other, name, old), preview(ver, name, new)
        diff = difflib.unified_diff(before, after, "before/" + name, "after/" + name)
        return jsonify(text="".join(after), diff="".join(
            line if line.endswith("\n") else line + "\n" for line in diff
        ))
    files = []
    for key in sorted(set(old) | set(new)):
        change = "added" if key not in old else "removed" if key not in new else (
            "same" if old[key] == new[key] else "changed")
        files.append(dict(name=key, change=change, size=(new.get(key) or old[key])[1]))
    return jsonify(base=base, files=files)
