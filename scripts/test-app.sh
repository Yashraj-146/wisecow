#!/usr/bin/env bash
# Test the container alone, with the same limits that Kubernetes uses.
#   scripts/test-app.sh [image]
set -euo pipefail
IMAGE=${1:-wisecow:local}
NAME=wisecow-test-$$
trap 'docker rm -f "$NAME" >/dev/null 2>&1 || true' EXIT

docker run -d --name "$NAME" --read-only --tmpfs /tmp:size=16m,mode=1777 \
	--cap-drop ALL --security-opt no-new-privileges --memory 256m \
	-p 127.0.0.1::4499 "$IMAGE" >/dev/null
PORT=$(docker port "$NAME" 4499/tcp | sed 's/.*://')
python3 "$(dirname "${BASH_SOURCE[0]}")/test_app.py" "$PORT"

check() { if [[ $2 == "$3" ]]; then echo "PASS: $1"; else echo "FAIL: $1 (got: $2)"; exit 1; fi; }
check "runs as user 10001" "$(docker exec "$NAME" id -u)" 10001
sleep 1
# The main folder stays while the server runs. Request folders must be gone.
check "request files are removed" "$(docker exec "$NAME" sh -c 'ls /tmp/wisecow.* | wc -l')" 0
zombies=$(docker exec "$NAME" bash -c 'cat /proc/[0-9]*/stat 2>/dev/null | grep -c ") Z " || true')
check "no leftover (zombie) processes" "$zombies" 0

# Stop while a request is still arriving: it must finish.
python3 "$(dirname "${BASH_SOURCE[0]}")/test_app.py" "$PORT" --slow &
client=$!
sleep 1
start=$SECONDS
docker stop --timeout 20 "$NAME" >/dev/null
took=$((SECONDS - start))
wait "$client" || { echo "FAIL: request lost during shutdown"; docker logs "$NAME" | tail; exit 1; }
check "stops cleanly" "$(docker inspect -f '{{.State.ExitCode}}' "$NAME")" 0
((took < 10)) || { echo "FAIL: stop took ${took}s"; exit 1; }
echo "PASS: stopped in ${took}s"
