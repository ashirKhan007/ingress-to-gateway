#!/usr/bin/env bash
# Demo shop, old gate and new gate in one local cluster. Needs docker, kind, kubectl, helm, openssl, python3 with PyYAML.
set -euo pipefail
cd "$(dirname "$0")/.."
SHOP_CHART=0.43.1 OLD_CHART=4.15.1 NEW_CHART=v1.10.1

# A fixed network, because one door is open to a single address: this machine's (172.30.0.1).
docker network inspect kind >/dev/null 2>&1 || docker network create kind --subnet 172.30.0.0/16 --gateway 172.30.0.1
kind get clusters | grep -qx gates || kind create cluster --name gates --wait 120s
kubectl config use-context kind-gates

# One small certificate authority. The old gate uses one certificate for all names, the new one gets a certificate per name.
mkdir -p out
if [ ! -f out/ca.pem ]; then
  openssl req -x509 -newkey rsa:2048 -nodes -days 30 -keyout out/ca.key -out out/ca.pem -subj "/CN=Demo CA" \
    -addext keyUsage=critical,keyCertSign 2>/dev/null
  for name in '*' shop office api grpc; do
    file=out/${name/'*'/all}
    openssl req -newkey rsa:2048 -nodes -keyout "$file.key" -out "$file.csr" -subj "/CN=$name.example.com" 2>/dev/null
    openssl x509 -req -in "$file.csr" -CA out/ca.pem -CAkey out/ca.key -days 30 -out "$file.pem" \
      -extfile <(printf "subjectAltName=DNS:$name.example.com\nauthorityKeyIdentifier=keyid\nsubjectKeyIdentifier=hash\n") 2>/dev/null
  done
fi

kubectl create namespace shop --dry-run=client -o yaml | kubectl apply -f -
s() { kubectl -n shop "$@"; }
secret() { s create secret "$@" --dry-run=client -o yaml | s apply -f -; }
secret tls example-com-tls --cert out/all.pem --key out/all.key
for name in shop office api grpc; do secret tls "$name-tls" --cert "out/$name.pem" --key "out/$name.key"; done
# Demo password, public on purpose. The new gate only reads the SHA form.
secret generic office-users --from-literal=auth="sara:$(openssl passwd -apr1 open-sesame)"
secret generic office-users-sha --from-literal=.htpasswd="sara:{SHA}$(printf open-sesame | openssl dgst -sha1 -binary | base64)"
s create configmap office --from-file=shop/office.py --dry-run=client -o yaml | s apply -f -
s apply -f shop/office.yaml
helm template shop opentelemetry-demo --repo https://open-telemetry.github.io/opentelemetry-helm-charts \
  --version "$SHOP_CHART" -n shop -f shop/values.yaml | s apply -f - &
shop=$!
helm upgrade --install old ingress-nginx --repo https://kubernetes.github.io/ingress-nginx --version "$OLD_CHART" \
  -n old-gate --create-namespace -f gates/old/values.yaml --wait --timeout 5m &
old=$!
helm upgrade --install new oci://docker.io/envoyproxy/gateway-helm --version "$NEW_CHART" \
  -n envoy-gateway-system --create-namespace --wait --timeout 5m &
new=$!
wait $shop; wait $old; wait $new
s wait --for=condition=Available deployment --all --timeout=600s
s apply -f gates/old/ingress.yaml
