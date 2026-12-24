"""Portable black-box demo. Only the explicitly selected disposable port is written to."""
import argparse
from contextlib import contextmanager
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import zipfile
import socket

import requests

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def server(port):
    if port:
        yield port
        return
    with tempfile.TemporaryDirectory(prefix="tracekit-verify-") as tmp:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = {k: v for k, v in os.environ.items() if not k.startswith("TRACEKIT_")}
        proc = subprocess.Popen([sys.executable, str(ROOT / "run.py"), "--port", str(port),
                                 "--database", str(Path(tmp) / "demo.db")], cwd=ROOT, env=env)
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError("Server exited before readiness")
                try:
                    if client().get(f"http://127.0.0.1:{port}/healthz",timeout=1).ok:
                        break
                except requests.RequestException:
                    pass
                time.sleep(.2)
            else:
                raise RuntimeError("Startup timeout")
            yield port
        finally:
            proc.terminate()
            proc.wait(timeout=10)


def client():
    s = requests.Session()
    s.trust_env = False
    s.headers["X-TraceKit"] = "1"
    return s


def verify(port):
    base = f"http://127.0.0.1:{port}"
    def call(c, path, data=None, files=None, status=200):
        method = "POST" if data is not None or files else "GET"
        r = c.request(method,base+path,json=data,files=files,timeout=15)
        if r.status_code != status:
            raise RuntimeError((path,r.status_code,r.text[:250]))
        return r
    def check(condition, step):
        if not condition:
            raise AssertionError(step)
        print("PASS",step)
    admin, member = client(),client()
    check(call(admin,"/healthz").json()["ok"], "health")
    home = call(admin, "/")
    check("text/html" in home.headers.get("Content-Type", ""), "home page")
    for name, mime in (("app.js", "javascript"), ("icons.js", "javascript"),
                       ("studio.js", "javascript"), ("versions.js", "javascript"),
                       ("style.css", "text/css"), ("studio.css", "text/css"),
                       ("versions.css", "text/css"), ("logo.svg", "image/svg+xml")):
        path = "/assets/" + name
        resource = call(admin, path)
        check(path in home.text and resource.content and mime in resource.headers.get("Content-Type", ""), name)
    for c, login in ((admin,"admin"),(member,"yurong")):
        call(c,"/api/login",dict(login=login,password="trace123"))
    check(call(member,"/api/session").json()["user"]["id"] == 2, "demo login")
    app = "/api/projects/" + str(call(admin,"/api/projects",
             {"name":"QA "+str(time.time_ns())},status=201).json()["id"])
    versions = app+"/versions"
    def upload(c,src,issue=None):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf,"w") as z:
            z.writestr("src/main.py",src)
        files = {"archive":("demo.zip",buf.getvalue(),"application/zip")}
        if issue:
            files["issue"] = (None,str(issue))
        return call(c,versions,files=files,status=201).json()["id"]
    first = upload(admin,"print(1)")
    issue = call(member,app+"/issues",dict(title="文件下载失败"),status=201).json()["id"]
    path="/api/issues/"+str(issue)
    def act(c, action, **fields):
        ver=call(c,path).json()["version"]
        return call(c,path,dict(action=action,version=ver,**fields)).json()
    act(admin,"分诊",kind="缺陷",priority="P1",module="文件存储",owner=2)
    tasks=act(member,"开始处理")["tasks"]
    second=upload(member,"print(2)",issue)
    act(member,"更新清单",checked=list(range(len(tasks))))
    act(member,"提交验证",snapshot=second,note="regression OK")
    check(act(admin,"验证通过",note="accepted")["snapshots"][0]["state"]=="passed","review")
    prefix=versions+"/"+str(second)
    check(call(admin,prefix+"/compare").json()["files"][0]["change"]=="changed","compare")
    call(admin,prefix+"/publish",dict(latest=first))
    check(call(member,versions).json()["latest"]==second,"publish")
    for i,version in enumerate((first,second),1):
        r=call(member,versions+f"/{version}/download")
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            check(z.read("src/main.py")==f"print({i})".encode(),"download version "+str(i))
    reply=call(member,app+"/ask",dict(question="如何上传修复版本？")).json()
    check(bool(reply["answer"]),"offline assistant")
    print("TRACEKIT_VERIFY_OK")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--write-to-test-port", type=int, help="Write demo data to a disposable local test instance")
    with server(parser.parse_args().write_to_test_port) as local:
        verify(local)
