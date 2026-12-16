"""Download only the fixed Qwen model, verifying its published LFS SHA-256."""

import hashlib
from pathlib import Path
import requests

NAME = "qwen2.5-1.5b-instruct-q4_k_m.gguf"
MODEL = Path(__file__).resolve().parent / "data" / NAME
DIGEST = "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"
SOURCES = [
    "https://modelscope.cn/models/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/master/",
    "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/",
]


def verify(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(2**20), b""):
            digest.update(chunk)
    return digest.hexdigest() == DIGEST


SIZE = 1117320736
BLOCK = 8 * 1024 * 1024


def fetch(index):
    start = index * BLOCK
    end = min(start + BLOCK, SIZE) - 1
    for attempt in range(6):
        try:
            base = SOURCES[attempt % len(SOURCES)]
            resp = requests.get(
                base + NAME,
                headers={"Range": f"bytes={start}-{end}"},
                timeout=(8, 35),
                stream=True,
            )
            with resp:
                if (
                    resp.status_code != 206
                    or resp.headers.get("Content-Range")
                    != f"bytes {start}-{end}/{SIZE}"
                ):
                    continue
                data = resp.content
                if len(data) == end - start + 1:
                    return data
        except requests.RequestException:
            pass
    raise RuntimeError(f"第 {index+1} 段下载失败，请检查网络后重试。")


def download():
    from concurrent.futures import ThreadPoolExecutor

    MODEL.parent.mkdir(exist_ok=True)
    if MODEL.is_file() and verify(MODEL):
        return
    tmp = MODEL.with_suffix(".part")
    first = tmp.stat().st_size // BLOCK if tmp.exists() else 0
    if first * BLOCK >= SIZE:
        first = 0
    with tmp.open("r+b" if tmp.exists() else "wb") as f, ThreadPoolExecutor(
        max_workers=4
    ) as pool:
        f.truncate(first * BLOCK)
        f.seek(first * BLOCK)
        for index in range(first, (SIZE + BLOCK - 1) // BLOCK, 8):
            for data in pool.map(
                fetch, range(index, min(index + 8, (SIZE + BLOCK - 1) // BLOCK))
            ):
                f.write(data)
                print(f"{f.tell()/1e6:.0f} / 1117 MB", flush=True)
    if not verify(tmp):
        tmp.unlink()
        raise RuntimeError("模型文件校验失败，请重新运行。")
    tmp.replace(MODEL)
    print("SHA-256 OK")


if __name__ == "__main__":
    download()
