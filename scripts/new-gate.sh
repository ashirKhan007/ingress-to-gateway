#!/usr/bin/env bash
# new-gate.sh converted : only what the official converter wrote
# new-gate.sh fixed     : the same plus our fixes
set -euo pipefail
cd "$(dirname "$0")/.."
kubectl apply -f gates/new/class.yaml -f gates/new/converted.yaml
if [ "$1" = fixed ]; then
  kubectl apply -f gates/new/fixes.yaml
  for route in partners-api-example-com old-link-shop-example-com; do
    kubectl -n shop patch httproute "$route" --type json -p "$(python3 -c '
import json, sys
print(json.dumps(json.load(open("gates/new/routes.json"))[sys.argv[1]]))' "$route")"
  done
fi
kubectl -n shop wait --for=condition=Programmed gateway/nginx --timeout=180s
sleep 10  # the settings reach the running gate a moment after they are accepted
kubectl get clienttrafficpolicy,backendtrafficpolicy,securitypolicy,httproute,grpcroute -n shop -o json | python3 -c '
import json, sys
bad = 0
for item in json.load(sys.stdin)["items"]:
    status = item.get("status", {})
    for parent in status.get("ancestors") or status.get("parents") or []:
        for c in parent["conditions"]:
            if c["type"] in ("Accepted", "ResolvedRefs") and c["status"] != "True":
                bad = 1
                print("NOT ACCEPTED", item["kind"], item["metadata"]["name"], c["reason"], c["message"])
sys.exit(bad)'
