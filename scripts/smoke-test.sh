#!/usr/bin/env bash
# Check the deployed app over HTTPS.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
URL="https://$HOST:$HTTPS_PORT"
# --resolve sends the name to this computer without using DNS.
request=(curl -sS --max-time 15 --resolve "$HOST:$HTTPS_PORT:127.0.0.1")
fail() { echo "FAIL: $*"; exit 1; }

# Ask the issuer which root CA is in use, so this still works after a rotation.
root_secret=$(kubectl -n "$NAMESPACE" get issuer wisecow-ca -o 'jsonpath={.spec.ca.secretName}')
# Only the public certificate is read, never the private key.
kubectl -n "$NAMESPACE" get secret "$root_secret" -o 'jsonpath={.data.tls\.crt}' |
	base64 --decode >"$tmp/root-ca.crt"

# Traefik may need a few seconds to load a new route and certificate.
for attempt in $(seq 1 30); do
	"${request[@]}" --cacert "$tmp/root-ca.crt" -f "$URL/health" >/dev/null 2>&1 && break
	((attempt < 30)) || fail "HTTPS is not ready"
	sleep 2
done
echo "PASS: /health works over trusted HTTPS"

code=$("${request[@]}" --cacert "$tmp/root-ca.crt" -o "$tmp/page" -w '%{http_code}' "$URL/")
[[ $code == 200 ]] || fail "/ returned $code"
grep -q '(oo)' "$tmp/page" || fail "no cow on the page"
echo "PASS: / returns 200 and a cow"

rc=0
"${request[@]}" "$URL/" >/dev/null 2>&1 || rc=$?
[[ $rc == 60 ]] || fail "expected certificate error 60 without the root CA, got $rc"
echo "PASS: HTTPS is refused when the root CA is not trusted"
sed -n '/<pre>/,/<\/pre>/p' "$tmp/page"
