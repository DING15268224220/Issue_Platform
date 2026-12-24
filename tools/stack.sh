#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-start}" in
  hold) exec flock -n /run/tracekit-issue.lock docker wait "$(docker compose ps -q gateway)" ;;
  stop) docker compose down; exit ;;
  status) docker compose ps -a; exit ;;
  start|build) ;;
  *) echo 'Usage: bash tools/stack.sh [start|stop|status|build|hold]'; exit 2 ;;
esac
if ! docker info >/dev/null 2>&1; then systemctl start docker; fi
python3 tools/cluster_env.py
if [ "${1:-start}" = build ] || ! docker image inspect tracekit-app:local >/dev/null 2>&1; then
  docker compose build init
fi
docker compose up -d --no-build
port=$(sed -n 's/^ISSUE_PORT=//p' .env | tr -d '\r')
for i in {1..45}; do
  if curl -fs --noproxy '*' --max-time 3 "http://127.0.0.1:$port/healthz" >/dev/null; then
    echo "TraceKit ready at http://127.0.0.1:$port"
    exit 0
  fi
  sleep 2
done
docker compose logs --tail 12 init gateway web1 worker1
exit 1
