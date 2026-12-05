#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "==> Building microservice Docker images..."
docker compose build

if command -v kind >/dev/null 2>&1; then
  CLUSTER_NAME="${KIND_CLUSTER:-kind}"
  if kind get clusters | grep -qx "$CLUSTER_NAME"; then
    echo "==> Loading images into kind cluster ($CLUSTER_NAME)..."
    for img in cybernews/classifier:latest cybernews/crawler:latest cybernews/api:latest cybernews/frontend:latest; do
      kind load docker-image "$img" --name "$CLUSTER_NAME"
    done
  fi
elif command -v k3s >/dev/null 2>&1; then
  echo "==> Importing images into k3s containerd..."
  docker save \
    cybernews/classifier:latest \
    cybernews/crawler:latest \
    cybernews/api:latest \
    cybernews/frontend:latest | sudo k3s ctr images import -
fi

echo "==> Applying Kubernetes manifests..."
kubectl apply -k "$ROOT_DIR/k8s"

echo "==> Waiting for deployments..."
kubectl -n cybernews rollout status deployment/postgres --timeout=120s
kubectl -n cybernews rollout status deployment/redis --timeout=120s
kubectl -n cybernews rollout status deployment/classifier --timeout=120s
kubectl -n cybernews rollout status deployment/api --timeout=120s
kubectl -n cybernews rollout status deployment/crawler --timeout=120s
kubectl -n cybernews rollout status deployment/frontend --timeout=120s

LAN_IP="$(hostname -I | awk '{print $1}')"
echo "==> CyberSec Feed is running on Kubernetes!"
echo "    Local URL : http://localhost:30080"
echo "    LAN URL   : http://${LAN_IP}:30080"
