"""First-run checks independent of the user's data directory and MIME settings."""
import mimetypes

from backend.app import create_app
from backend.gateway import create_gateway
from backend.storage import initialize


def test_fresh_database_and_ui(tmp_path, monkeypatch):
    path = tmp_path / "全新 项目" / "data" / "demo.db"
    initialize(path, True)
    assert path.is_file()

    def unavailable(*args, **kwargs):
        raise PermissionError("no system MIME registry")

    monkeypatch.setattr(mimetypes, "guess_type", unavailable)
    app = create_app(path)
    gateway = create_gateway(path, [])
    assert app.config["SESSION_COOKIE_NAME"] != gateway.config["SESSION_COOKIE_NAME"]
    for server in (app, gateway):
        client = server.test_client()
        for url, expected in [
            ("/", "text/html"), ("/assets/style.css", "text/css"),
            ("/assets/app.js", "text/javascript"), ("/assets/logo.svg", "image/svg+xml"),
        ]:
            with client.get(url) as response:
                assert response.status_code == 200 and response.mimetype == expected
        assert client.get("/assets/missing.js").status_code == 404
        assert client.post("/api/login", json=["invalid"], headers={"X-TraceKit": "1"}).status_code == 400
