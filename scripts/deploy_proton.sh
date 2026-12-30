#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="${CAMPLY_REPO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
CADDY_DIR="${CADDY_DIR:-$HOME/services/caddy}"

echo "==> Starting shared Caddy reverse proxy"
cd "${CADDY_DIR}"
docker compose up -d

echo "==> Building & starting Camply Web Portal (with Caddy proxy network)"
cd "${REPO_DIR}"
docker compose -f docker-compose.yml -f docker-compose.proxy.yml up -d --build

echo "==> Waiting for portal health check..."
for i in $(seq 1 20); do
  if curl -fsS http://127.0.0.1:8080/api/health >/dev/null 2>&1; then
    echo "    Portal is healthy!"
    break
  fi
  sleep 2
done

docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
echo ""
echo "Portal URL: http://camp.internal (fallback: http://<server-ip>:8080)"
