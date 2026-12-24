# TraceKit 镜像：单镜像同时支持单进程、网关、Issue 实例、outbox worker 四种角色。
# 启动命令由 docker-compose.yml 按角色区分，镜像本身不保存会话状态。
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend ./backend
COPY frontend ./frontend
COPY run.py run_cluster.py ./

# 数据库与生成的密钥放在 data 卷，容器重建后演示数据与登录状态不丢。
RUN mkdir -p /app/data
VOLUME ["/app/data"]

EXPOSE 5090

HEALTHCHECK --interval=15s --timeout=3s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:5090/healthz', timeout=3).status == 200 else 1)"

CMD ["python", "run.py", "--open"]
