#!/usr/bin/env bash
# Ask cert-manager to reissue the app certificate now. The root CA is not changed.
# Normal renewal is automatic. This is for testing and for root CA rotation.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
serial() {
	kubectl -n "$NAMESPACE" get secret wisecow-tls -o 'jsonpath={.data.tls\.crt}' |
		base64 --decode | openssl x509 -noout -serial
}
old=$(serial)
kubectl -n "$NAMESPACE" patch certificate wisecow-tls --subresource=status --type=merge -p \
	"{\"status\":{\"conditions\":[{\"type\":\"Issuing\",\"status\":\"True\",\"reason\":\"ManuallyTriggered\",\"message\":\"Renewal requested by hand\",\"lastTransitionTime\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\"}]}}"
for _ in $(seq 1 30); do
	new=$(serial)
	[[ $new != "$old" ]] && { echo "Renewed: $old -> $new"; exit 0; }
	sleep 1
done
echo "The certificate was not renewed. Check: kubectl -n $NAMESPACE describe certificate wisecow-tls"
exit 1
