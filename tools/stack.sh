#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mode=${1:-start}
case "$mode" in
  hold) exec flock -n /run/tracekit-issue.lock docker wait "$(docker compose ps -q gateway)" ;;
  start|build|stop|status) ;;
  *) echo 'Usage: bash tools/stack.sh [start|stop|status|build|hold]'; exit 2 ;;
esac
if ! docker info >/dev/null 2>&1; then systemctl start docker; fi

# A second checkout must not initialize new passwords against existing volumes.
if [[ ! -f .env ]]; then
  if [[ "$mode" == stop || "$mode" == status ]] ||
     docker volume inspect "${COMPOSE_PROJECT_NAME:-tracekit-issue}_database" >/dev/null 2>&1; then
    echo "找不到原部署的 .env。请从原项目目录启动，或恢复原配置。现有数据已保留。" >&2
    exit 1
  fi
  python3 tools/cluster_env.py
fi

db=$(docker compose ps -a -q db)
if [[ -n "$db" ]]; then
  owner=$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$db")
  if [[ -n "$owner" && ! "$owner" -ef . ]]; then
    echo "此 Docker 项目已由另一目录管理，请使用原目录：$owner" >&2
    exit 1
  fi
fi
case "$mode" in
  stop) docker compose down; exit ;;
  status) docker compose ps -a; exit ;;
esac

port=$(sed -n 's/^ISSUE_PORT=//p' .env | tr -d '\r')
port=${ISSUE_PORT:-${port:-18090}}
url="http://127.0.0.1:$port"
ready() {
  curl -fs --noproxy '*' --max-time 3 "$url/healthz" | grep -Eq '"mode"[[:space:]]*:[[:space:]]*"cluster"'
}
if [[ "$mode" == start ]]; then
  running=$(docker compose ps --services --status running | sort | xargs)
  if [[ "$running" == "cache db gateway storage web1 web2 worker1 worker2" ]] &&
     [[ "$(docker compose port gateway 80)" == "127.0.0.1:$port" ]] && ready; then
    echo "TraceKit 已运行，直接打开 $url"
    exit 0
  fi
fi

image=$(docker compose config --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["services"]["init"]["image"])')
if [[ "$mode" == build ]] || ! docker image inspect "$image" >/dev/null 2>&1; then
  echo "构建应用镜像。首次安装需要网络，若下载 Flask 失败请检查 .env 中的 TRACEKIT_PIP_INDEX。"
  echo "可在 .env 增加 TRACEKIT_PIP_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple 后重试。"
  if ! docker compose build init; then
    echo "构建失败，已有服务未重启。网络受限时请按 docs/部署指南.md 设置可访问的 Python 包源后再试。" >&2
    exit 1
  fi
else
  echo "复用本地镜像 $image，跳过构建。更新源码后请用 --build 重新构建。"
fi
docker compose up -d --no-build
for i in {1..45}; do
  if ready; then
    echo "TraceKit ready at $url"
    exit 0
  fi
  sleep 2
done
docker compose logs --tail 12 init gateway web1 worker1
exit 1
