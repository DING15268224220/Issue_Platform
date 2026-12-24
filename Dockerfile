FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements*.txt ./
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
RUN pip install --timeout 15 --retries 2 --no-cache-dir -r requirements-cluster.txt
COPY backend ./backend
COPY frontend ./frontend
COPY run.py run_cluster.py install_ai.py ./
RUN mkdir /app/data && chown 10001:10001 /app/data
USER 10001:10001
EXPOSE 5090
CMD ["python", "run.py"]
