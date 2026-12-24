FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources && \
    apt-get -o Acquire::Retries=2 update && \
    apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
COPY requirements*.txt ./
ARG PIP_INDEX_URL=https://pypi.org/simple
RUN pip install --timeout 15 --retries 2 --no-cache-dir -r requirements-cluster.txt
COPY backend ./backend
COPY frontend ./frontend
COPY run.py run_cluster.py install_ai.py ./
RUN mkdir /app/data && chown 10001:10001 /app/data
USER 10001:10001
EXPOSE 5090
ENV TRACEKIT_HOST=0.0.0.0
CMD ["python", "run.py"]
