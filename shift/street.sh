#!/usr/bin/env bash
# Starts the small load balancer that decides how many shoppers go to which gate.
set -euo pipefail
cd "$(dirname "$0")"
GATES=$(docker inspect -f '{{.NetworkSettings.Networks.kind.IPAddress}}' gates-control-plane)
docker rm -f street >/dev/null 2>&1 || true
docker run -d --name street --network kind -e "GATES=$GATES" -p 127.0.0.1:8443:8443 -p 127.0.0.1:9999:9999 \
  -v "$PWD/haproxy.cfg:/usr/local/etc/haproxy/haproxy.cfg:ro" haproxy:3.2-alpine >/dev/null
sleep 3
docker logs street
