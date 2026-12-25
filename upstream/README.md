# Patch for ingress2gateway (draft, not sent)

`grpc-shared-certificate-warning.patch` applies to ingress2gateway main at `ffcd125`. It adds one warning: a gRPC host that
shares its certificate with other hosts may lose HTTP/2 on the new gate, and gRPC with it. Three test cases are included
and the package's tests pass. The converted output does not change.
