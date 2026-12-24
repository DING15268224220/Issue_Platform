"""Serve the bundled UI consistently, even without a system MIME registry."""
from pathlib import Path

from flask import Flask, send_from_directory


FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
TYPES = {
    ".html": "text/html",
    ".css": "text/css",
    ".js": "text/javascript",
    ".svg": "image/svg+xml",
    ".txt": "text/plain",
}


def web_app(name):
    app = Flask(name, static_folder=None)

    @app.get("/")
    @app.get("/assets/<path:filename>")
    def asset(filename="index.html"):
        mime = TYPES.get(Path(filename).suffix.lower(), "application/octet-stream")
        return send_from_directory(FRONTEND, filename, mimetype=mime)

    return app
