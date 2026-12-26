# Patch for ingress2gateway (submitted, not merged)

Sent as [pull request 437](https://github.com/kubernetes-sigs/ingress2gateway/pull/437) on 2026-12-26. It is waiting for review.

`grpc-shared-certificate-warning.patch` applies to ingress2gateway main at `ffcd125`. It adds one warning: a gRPC host that
shares its certificate with other hosts may lose HTTP/2 on the new gate, and gRPC with it. Three test cases are included
and the package's tests pass. The converted output does not change.
