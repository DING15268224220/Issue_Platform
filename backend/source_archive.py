"""Bounded source snapshots. Never extract or execute uploaded code."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import time
import unicodedata
import zipfile
import zlib
from urllib.parse import quote

import requests

from flask import abort

MIB = 1024 * 1024
LIMIT = 32 * MIB
MAX_FILES = 3000
IGNORE = {".git", ".svn", ".hg", ".venv", "node_modules", "__pycache__", "__macosx", ".ds_store"}


def safe_name(name):
    parts = name.split("/")
    if (not name or len(name) > 500 or re.search(r'[\x00-\x1f\\:*?"<>|]', name)
            or any(not part or part.endswith((" ", ".")) or len(part.encode()) > 255
                   or re.match(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", part)
                   for part in parts)):
        abort(400, "项目包含不安全或过长的文件路径")
    lower = [s.casefold() for s in parts]
    if any(p in IGNORE for p in lower):
        return False
    for p in lower:
        if ((p == ".env" or p.startswith(".env.")) and p not in {".env.example", ".env.sample", ".env.template"}
                or p in {"id_rsa", "id_ed25519", ".netrc", ".npmrc", "session.key", "service.key"}
                or p.endswith((".p12", ".pfx", ".key", ".pem"))):
            abort(400, "发现本地密钥或环境配置文件，请移除后再上传")
    return True


def pack(entries):
    target = io.BytesIO()
    manifest = {}
    paths, dirs = set(), set()
    total = skipped = 0
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as z:
        for name, size, mode, source in entries:
            if not safe_name(name):
                skipped += 1
                continue
            if stat.S_IFMT(mode) not in (0, stat.S_IFREG):
                abort(400, "不支持符号链接或特殊文件")
            key = unicodedata.normalize("NFC", name).casefold()
            parents = {key[:i] for i, c in enumerate(key) if c == "/"}
            if key in dirs or key in paths or parents & paths:
                abort(400, "项目内有重名文件或目录冲突")
            paths.add(key)
            dirs.update(parents)
            if len(paths) > MAX_FILES or size + total > 128 * MIB:
                abort(413, "项目解压后最多 128 MiB、3000 个文件")
            with source() as src:
                data = src.read(128 * MIB - total + 1)
            total += len(data)
            if total > 128 * MIB:
                abort(413, "项目解压后超过 128 MiB")
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            perm = 0o755 if mode & 0o111 else 0o644
            entry.external_attr = (stat.S_IFREG | perm) << 16
            z.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=4)
            manifest[name] = [hashlib.sha256(data).hexdigest(), len(data), perm]
            if target.tell() > LIMIT:
                abort(413, "打包后超过 32 MiB")
    if not manifest:
        abort(400, "未找到可保存的源码文件")
    blob = target.getvalue()
    if len(blob) > LIMIT:
        abort(413, "打包后超过 32 MiB")
    return blob, json.dumps(manifest, sort_keys=True, ensure_ascii=False), skipped


def read_zip(stream, strip_root=False):
    try:
        with zipfile.ZipFile(stream) as z:
            if len(z.filelist) > 6000:
                abort(413, "ZIP 中的条目过多")
            def files():
                for info in z.infolist():
                    if info.flag_bits & 1 or info.compress_type not in (0, 8):
                        abort(400, "请使用未加密的普通 ZIP 文件")
                    if info.orig_filename != info.filename:
                        abort(400, "ZIP 文件名不合法")
                    if info.is_dir():
                        safe_name(info.filename[:-1])
                        continue
                    name = info.filename.partition("/")[2] if strip_root else info.filename
                    yield name, info.file_size, info.external_attr >> 16, lambda: z.open(info)
            return pack(files())
    except (zipfile.BadZipFile, EOFError, NotImplementedError, UnicodeError, zlib.error, ValueError):
        abort(400, "无法读取项目，请检查 ZIP 是否完整")


def remote_address(url, ref):
    match = re.fullmatch(
        r"https://(github\.com|gitee\.com|gitlab\.com)/([A-Za-z0-9_-][\w.-]*(?:/[A-Za-z0-9_-][\w.-]*){1,5})/?",
        url, re.ASCII)
    if not match or len(url) > 240 or ".." in url:
        abort(400, "请粘贴 GitHub、Gitee 或 GitLab 的 HTTPS 仓库首页地址")
    host, repo = match.groups()
    if host != "gitlab.com" and repo.count("/") != 1:
        abort(400, "请填写仓库首页，在分支栏单独填写分支名")
    if ref and (not re.fullmatch(r"[\w][\w./-]{0,119}", ref) or ".." in ref
                or "//" in ref or ref.endswith((".", "/"))):
        abort(400, "分支名格式错误")
    return "https://" + host + "/" + repo.removesuffix(".git")


def github_zip(url, ref):
    repo = url.removeprefix("https://github.com/")
    endpoint = f"https://codeload.github.com/{repo}/zip/{quote(ref or 'HEAD', safe='/')}"
    # Use only the fixed download host. Never load credentials from .netrc.
    with requests.Session() as session:
        session.trust_env = False
        proxies = {"https": os.environ["HTTPS_PROXY"]} if os.getenv("HTTPS_PROXY") else {}
        with session.get(endpoint, stream=True, allow_redirects=False, timeout=(8, 16), proxies=proxies) as r:
            if r.status_code != 200:
                return None
            raw = io.BytesIO()
            deadline = time.monotonic() + 32
            for block in r.iter_content(65536):
                if time.monotonic() > deadline or raw.tell() + len(block) > LIMIT:
                    abort(413, "拉取超过时限或 32 MiB，请上传精简的项目 ZIP")
                raw.write(block)
    with zipfile.ZipFile(raw) as z:
        sha = z.comment.decode("ascii", errors="ignore").strip()
        if not re.fullmatch("[0-9a-f]{40,64}", sha):
            return None
    return sha, read_zip(raw, strip_root=True)


def fetch_remote(url, ref):
    if url.startswith("https://github.com/"):
        try:
            result = github_zip(url, ref)
            if result:
                return result
        except (requests.RequestException, zipfile.BadZipFile):
            pass

    git = shutil.which("git")
    if not git:
        abort(503, "远程拉取需要安装 Git，也可以直接上传 ZIP")
    with tempfile.TemporaryDirectory(prefix="tracekit-") as tmp:
        # No user config, saved credentials, prompts, working tree, hooks or submodules.
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "PATH", "SYSTEMROOT", "TEMP", "TMP", "HTTPS_PROXY", "NO_PROXY", "SSL_CERT_FILE"}}
        env.update(HOME=tmp, USERPROFILE=tmp, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                   GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="https", GIT_LFS_SKIP_SMUDGE="1")
        flags = [git, "-c", "credential.helper=", "-c", "http.followRedirects=false",
                 "-c", "core.hooksPath=" + tmp + "/no-hooks", "-c", "http.version=HTTP/1.1"]
        dest = Path(tmp) / "source.zip"
        repo = Path(tmp) / "repo"
        branch = ["--branch", ref] if ref else []
        try:
            cmd = flags + ["clone", "--bare", "--depth=1", "--single-branch", "--no-tags",
                           *branch, "--", url + ".git", str(repo)]
            with subprocess.Popen(cmd, cwd=tmp, env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
                deadline = time.monotonic() + 42
                while proc.poll() is None:
                    if time.monotonic() > deadline or sum(
                        f.stat().st_size for f in (repo / "objects" / "pack").glob("*") if f.is_file()
                    ) > 96 * MIB:
                        proc.kill()
                        abort(502, "拉取超时或仓库过大，请检查网络，或上传精简的源码 ZIP")
                    time.sleep(.2)
                if proc.returncode:
                    abort(502, "拉取失败，请检查公开访问权限、分支和服务器网络，或上传 ZIP")
            def run(*args):
                return subprocess.check_output(flags + list(args), cwd=repo, env=env,
                                               stderr=subprocess.DEVNULL, timeout=20)
            sha = run("rev-parse", "--verify", "HEAD").decode().strip()
            entries = run("ls-tree", "-rlz", "HEAD").split(b"\0")
            if len(entries) > 6001 or sum(int(e.split(b"\t", 1)[0].split()[-1])
                    for e in entries if e and b" blob " in e.split(b"\t", 1)[0]) > 128 * MIB:
                abort(413, "远程项目过大，请上传精简的源码 ZIP")
            run("archive", "--format=zip", "--output=" + str(dest), "HEAD")
            if dest.stat().st_size > LIMIT:
                abort(413, "远程项目打包后超过 32 MiB")
            return sha, read_zip(dest)
        except (subprocess.SubprocessError, OSError, ValueError):
            abort(502, "读取远程版本失败，请检查仓库是否为空或改用 ZIP")
