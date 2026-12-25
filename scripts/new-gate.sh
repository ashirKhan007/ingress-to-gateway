#!/usr/bin/env bash
# new-gate.sh converted : only what the official converter wrote
# new-gate.sh fixed     : the same plus our fixes
set -euo pipefail
cd "$(dirname "$0")/.."
kubectl apply -f gates/new/class.yaml -f gates/new/converted.yaml
if [ "$1" = fixed ]; then
  kubectl apply -f gates/new/fixes.yaml
  for object in httproute/partners-api-example-com httproute/old-link-shop-example-com gateway/nginx; do
    kubectl -n shop patch "$object" --type json -p "$(python3 -c '
import json, sys
print(json.dumps(json.load(open("gates/new/changes.json"))[sys.argv[1]]))' "$object")"
  done
fi
kubectl -n shop wait --for=condition=Programmed gateway/nginx --timeout=180s
sleep 10  # the settings reach the running gate a moment after they are accepted
if [ "$1" = fixed ]; then
  # The cookie of the office door is the last one to arrive.
  address=$(docker inspect -f '{{.NetworkSettings.Networks.kind.IPAddress}}' gates-control-plane)
  for second in $(seq 90); do
    if curl -s --cacert out/ca.pem -D- -o /dev/null -u sara:open-sesame \
        --connect-to "office.example.com:443:$address:31443" https://office.example.com/orders | grep -qi '^set-cookie: office='; then
      echo "all fixes active $((second + 9)) seconds after the gate accepted them"
      break
    fi
    sleep 1
  done
fi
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
