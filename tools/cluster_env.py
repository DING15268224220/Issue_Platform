from pathlib import Path
import secrets

path = Path(__file__).resolve().parents[1] / ".env"
if not path.exists():
    with path.open("x", encoding="ascii", newline="\n") as f:
        f.write("ISSUE_PORT=18090\n")
        for key in ("DB_PASSWORD", "S3_SECRET", "TRACEKIT_SECRET"):
            f.write(f"{key}={secrets.token_hex(32)}\n")
    path.chmod(0o600)
