"""Execute the JSON examples in the design report with real role-specific sessions."""

import json
from pathlib import Path
import re

from backend.app import create_app
from tests.test_versions import ROOT, post, upload


def test_design_report_workflow(tmp_path):
    report = (Path(__file__).resolve().parents[1] / "docs" / "设计报告.md").read_text(encoding="utf-8")
    example = report.split("### 5.2 ", 1)[1].split("### 5.3 ", 1)[0]
    bodies = [json.loads(s) for s in re.findall(r"```json\n(.*?)\n```", example, re.S)]
    create, assign, start, checklist, review, accept, publish = bodies
    app = create_app(tmp_path / "example.db")
    admin, member = app.test_client(), app.test_client()
    for client, login in [(admin, "admin"), (member, "yurong")]:
        assert post(client, "/api/login", login=login, password="trace123").status_code == 200
    assert upload(admin).json["id"] == 1
    created = post(member, "/api/projects/1/issues", **create)
    assert created.status_code == 201
    issue = f"/api/issues/{created.json['id']}"

    def act(client, body, state, version):
        response = post(client, issue, **body)
        assert response.status_code == 200, response.json
        assert (response.json["state"], response.json["version"]) == (state, version)
        return response.json

    act(admin, assign, "待处理", 2)
    act(member, start, "处理中", 3)
    act(member, checklist, "处理中", 4)
    candidate = upload(member, data=b"print(2)", issue=str(created.json["id"]))
    assert candidate.json["id"] == 2
    assert act(member, review, "待验证", 5)["snapshots"][0]["state"] == "review"
    assert act(admin, accept, "已关闭", 6)["snapshots"][0]["state"] == "passed"
    assert admin.get(ROOT).json["latest"] == 1
    assert post(admin, ROOT + "/2/publish", **publish).status_code == 200
    assert member.get(ROOT).json["latest"] == 2
    assert member.get(issue).json["version"] == 6
