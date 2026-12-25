#!/usr/bin/env bash
# Create the k3d cluster if needed, then deploy Wisecow to it.
#   scripts/deploy-local.sh             build the image here and deploy it
#   IMAGE=name:tag scripts/deploy-local.sh   deploy an image Docker already has
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

K3S_IMAGE=rancher/k3s:v1.36.4-k3s1
CERT_MANAGER_VERSION=v1.22.0
CERT_MANAGER_SHA256=31988d40b809e2a07393c3fbcb954601bc262fb50e2c6bfb394f8acf57a348fd

for tool in docker k3d kubectl curl shasum; do
	command -v "$tool" >/dev/null || { echo "Please install $tool."; exit 1; }
done
docker info >/dev/null 2>&1 || { echo "Please start Docker."; exit 1; }

if [[ -z ${IMAGE:-} ]]; then
	echo "==> Building the image"
	docker build --tag wisecow:local "$ROOT"
	# A tag based on the content makes Kubernetes notice every change.
	id=$(docker image inspect --format '{{.Id}}' wisecow:local)
	IMAGE="wisecow:${id:7:12}"
	docker tag wisecow:local "$IMAGE"
fi

if ! k3d cluster get "$CLUSTER" >/dev/null 2>&1; then
	echo "==> Creating the cluster (this computer only)"
	k3d cluster create "$CLUSTER" \
		--image "$K3S_IMAGE" \
		--api-port 127.0.0.1:6550 \
		--port "127.0.0.1:$HTTPS_PORT:443@loadbalancer" \
		--k3s-arg "--disable=metrics-server@server:0" \
		--kubeconfig-update-default=false \
		--kubeconfig-switch-context=false \
		--wait --timeout 300s
fi
mkdir -p "$ROOT/.kube"
(umask 077 && k3d kubeconfig get "$CLUSTER" >"$KUBECONFIG")

echo "==> Installing cert-manager $CERT_MANAGER_VERSION"
manifest=$(mktemp)
trap 'rm -f "$manifest"' EXIT
curl -fsSL --retry 3 -o "$manifest" \
	"https://github.com/cert-manager/cert-manager/releases/download/$CERT_MANAGER_VERSION/cert-manager.yaml"
echo "$CERT_MANAGER_SHA256  $manifest" | shasum -a 256 -c - >/dev/null
kubectl apply --server-side -f "$manifest" >/dev/null
for name in cert-manager cert-manager-cainjector cert-manager-webhook; do
	kubectl -n cert-manager rollout status "deployment/$name" --timeout=300s
done

echo "==> Loading $IMAGE into the cluster"
k3d image import "$IMAGE" --cluster "$CLUSTER"

echo "==> Deploying"
# The cert-manager webhook can need a few seconds more after it says it is ready.
for attempt in 1 2 3 4 5 6; do
	kubectl kustomize "$ROOT/k8s" |
		sed "s|image: wisecow:local|image: $IMAGE|" |
		kubectl apply -f - && break
	((attempt < 6)) || { echo "Could not apply the files."; exit 1; }
	sleep 5
done
kubectl -n "$NAMESPACE" wait --for=condition=Ready certificate --all --timeout=120s
kubectl -n "$NAMESPACE" rollout status deployment/wisecow --timeout=180s

echo "==> Ready: https://$HOST:$HTTPS_PORT"
