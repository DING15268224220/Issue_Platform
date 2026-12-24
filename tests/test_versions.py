import io
import zipfile

import pytest

from backend.app import create_app
from backend.source_archive import read_zip

ROOT = "/api/projects/1/versions"
HEAD = {"X-TraceKit": "1"}


def archive(name="app.py", data=b"print(1)\n"):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as z:
        z.writestr(name, data)
    output.seek(0)
    return output


def upload(client, name="app.py", data=b"print(1)\n", **fields):
    return client.post(ROOT, data=dict(archive=(archive(name, data), "code.zip", "application/zip"), **fields), headers=HEAD)


def post(c, path, **args):
    return c.post(path, json=args, headers=HEAD)


@pytest.fixture(scope="module")
def actors(tmp_path_factory):
    app = create_app(tmp_path_factory.mktemp("sources") / "snapshots.db")
    def sign(name):
        c = app.test_client()
        assert post(c, "/api/login", login=name, password="trace123").status_code == 200
        return c
    return sign("admin"), sign("yurong"), sign("ligen")


def test_archive_lifecycle(actors):
    admin, member, other = actors
    first = upload(admin)
    assert first.status_code == 201, first.json
    assert upload(admin).json["unchanged"]
    base = first.json["id"]
    assert upload(member).status_code == 403
    assert upload(other, issue="80").status_code == 403
    candidate = upload(member, data=b"print(2)\n", issue="80")
    assert candidate.status_code == 201, candidate.json
    version = candidate.json["id"]
    path = ROOT + "/" + str(version)
    assert other.get(path+"/download").status_code == 404
    assert admin.get(path.replace("/1/", "/2/")+"/download").status_code == 404
    assert other.get(ROOT+f"/{base}/compare?base={version}").status_code == 404
    assert admin.get(path+"/compare").json["files"][0]["change"] == "changed"
    assert "+print(2)" in member.get(path+"/compare?file=app.py").json["diff"]
    assert post(admin, path+"/publish", latest=base).status_code == 409
    issue = "/api/issues/80"
    def act(c, action, expected=200, **fields):
        r = post(c, issue, version=c.get(issue).json["version"], action=action, **fields)
        assert r.status_code == expected, r.json
        return r.json
    act(member, "更新清单", checked=[0,1,2])
    act(member, "提交验证", 409, note="错误版本", snapshot=base)
    assert member.get(issue).json["state"] == "处理中"
    assert act(member, "提交验证", note="已测", snapshot=version)["snapshots"][0]["state"] == "review"
    assert act(admin,"退回",note="补用例")["snapshots"][0]["state"] == "returned"
    new = upload(member, data=b"print(3)\n", issue="80").json["id"]
    act(member, "更新清单", checked=[0,1,2])
    act(member, "提交验证", note="已复测", snapshot=new)
    assert act(admin, "验证通过", note="OK")["snapshots"][0]["state"] == "passed"
    assert post(admin, ROOT+f"/{new}/publish", latest=base).status_code == 200
    assert other.get(ROOT).json["latest"] == new
    for key, content in [(base,b"print(1)\n"),(new,b"print(3)\n")]:
        r = other.get(ROOT+f"/{key}/download")
        assert zipfile.ZipFile(io.BytesIO(r.data)).read("app.py") == content


@pytest.mark.parametrize("path", ["../evil", "a/../b", "/abs", "C:/dir", ".env", "a/id_rsa", "a/CON.txt"])
def test_unsafe_archives(actors,path):
    assert upload(actors[0],path).status_code == 400


def test_folder(actors):
    r=actors[0].post(ROOT,headers=HEAD,data={"paths":["src/main.py","README.md"],
        "files":[(io.BytesIO(b"x"),"main.py","text/plain"),(io.BytesIO(b"hello"),"README.md","text/plain")]})
    assert r.status_code == 201,r.json
    assert actors[0].get(ROOT).json["versions"][0]["file_count"]==2


@pytest.mark.parametrize("url",["http://github.com/u/repo","https://github.com.evil.test/a/b",
    "https://gitee.com/user/project?token=x","https://127.0.0.1/local/demo",
    "https://token@github.com/u/r","https://github.com/u/../r"])
def test_no_arbitrary_hosts(actors,url):
    assert post(actors[0],ROOT,action="link",url=url).status_code == 400


def test_link_and_sync_without_network(actors, monkeypatch):
    admin, member, _ = actors
    url = "https://gitee.com/demo/code"
    def fetch(address, ref):
        assert (address,ref) == (url,"main")
        return "a"*40, read_zip(archive("demo.txt"))
    monkeypatch.setattr("backend.versions.fetch_remote",fetch)
    assert post(admin,ROOT,action="link",url=url+".git",ref="main").status_code == 201
    assert post(admin,ROOT,action="sync").json["unchanged"]
    assert member.get(ROOT).json["remote"] is None
    assert post(member,ROOT+"/unlink").status_code == 403
    assert post(admin,ROOT+"/unlink").status_code == 200
    assert admin.get(ROOT).json["remote"] is None


def test_publication_requires_current_baseline_and_confirmation(tmp_path):
    app = create_app(tmp_path / "baseline.db")
    admin, member = app.test_client(), app.test_client()
    for c, login in [(admin, "admin"), (member, "yurong")]:
        assert post(c, "/api/login", login=login, password="trace123").status_code == 200
    initial = upload(admin).json["id"]
    fix = upload(member, data=b"fix", issue="80").json["id"]
    issue = "/api/issues/80"

    def act(client, action, **fields):
        version = client.get(issue).json["version"]
        assert post(client, issue, action=action, version=version, **fields).status_code == 200

    act(member, "更新清单", checked=[0, 1, 2])
    act(member, "提交验证", snapshot=fix, note="已复测")
    act(admin, "验证通过", note="通过")
    latest = upload(admin, data=b"other change").json["id"]
    path = f"{ROOT}/{fix}/publish"
    assert post(admin, path).status_code == 400
    assert post(admin, path, latest=True).status_code == 400
    assert post(admin, path, latest=initial, confirmed=True).status_code == 409
    assert post(admin, path, latest=latest).status_code == 409
    assert admin.get(ROOT).json["latest"] == latest
    assert post(admin, path, latest=latest, confirmed=True).status_code == 200
    act(admin, "重新打开", note="问题复发")
    assert member.get(ROOT).json["latest"] == fix


def test_same_files_in_different_order_do_not_create_version(tmp_path):
    admin = create_app(tmp_path / "order.db").test_client()
    assert post(admin, "/api/login", login="admin", password="trace123").status_code == 200

    def submit(paths):
        files = [(io.BytesIO(name.encode()), name, "text/plain") for name in paths]
        return admin.post(ROOT, headers=HEAD, data={"paths": paths, "files": files})

    first = submit(["a.py", "b.py"])
    assert first.status_code == 201
    again = submit(["b.py", "a.py"])
    assert again.status_code == 200 and again.json["unchanged"]
    assert len(admin.get(ROOT).json["versions"]) == 1
