#!/usr/bin/env bash
# Delete only the Wisecow cluster and its kubeconfig file.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
k3d cluster delete "$CLUSTER"
rm -f "$KUBECONFIG"
