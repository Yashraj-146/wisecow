# Shared settings, loaded by the other scripts.
# Everything uses this project's own kubeconfig, never ~/.kube/config.
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
CLUSTER=wisecow
NAMESPACE=wisecow
HOST=wisecow.localhost
HTTPS_PORT=8443
export KUBECONFIG="$ROOT/.kube/config"
