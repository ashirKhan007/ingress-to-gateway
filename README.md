# From ingress-nginx to Gateway API: what breaks, measured

Big websites are many small programs behind one gate. The gate reads each request and sends it to the right program.
A very common free gate, ingress-nginx, was [retired in March 2026](https://kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/):
no more security fixes. The Kubernetes committees say about [half of cloud native environments](https://www.kubernetes.io/blog/2026/01/29/ingress-nginx-statement/)
rely on it, and that none of the alternatives is a drop-in replacement.

There is an official converter, [ingress2gateway](https://github.com/kubernetes-sigs/ingress2gateway). This project answers the
question that comes after it: **if I move a real microservices shop with the converter, what still breaks, and how do I
switch without losing orders?**

## Result

The same 31 visits were sent to the old and the new gate.

| New gate | Visits answered differently |
|---|---|
| Converter output only | **18 of 31** |
| With the fixes in this repository | **3 of 31**, all three [looked at and accepted](tests/accepted.json) |

Then shoppers who really buy something were moved over in steps (10, 25, 50, 100%):

| Drill | Shopping trips | Failed |
|---|---|---|
| Everything goes well | 375 | **0** |
| Someone breaks the new gate at the 50% step | 302 | **6**, then everybody was sent back to the old gate automatically, less than a second after the mistake. None of the 55 trips after that failed |

Every push repeats all of this in a fresh cluster on GitHub Actions. The numbers above are from
[one run](docs/results/). The next run gave the same 18 and 3, then 0 of 429 and 5 of 378 failed trips.

## The differences that hurt

| What a visitor sees with the converter output only | Did the converter warn? | Fix |
|---|---|---|
| **The office opens without a password** | Yes | `SecurityPolicy` with the users in SHA form, the only form Envoy Gateway reads |
| **The phone app (gRPC) cannot connect, browsers lose HTTP/2** | Only "gRPC support is not fully implemented" | A certificate per name. See below |
| **A visitor can fake their own address** (`X-Forwarded-For`, `X-Real-IP`) | No | Drop what the visitor sent, set it at the gate |
| Login accepts any number of tries | Yes | Rate limit per address |
| Requests with a header like `partner_id` are refused (400) | No | `withUnderscoresAction: DropHeader`, as the old gate did |
| Browsers are no longer told to always use https (HSTS) | No | Header set at the gate |
| The 1 MB upload limit is gone where nobody had written it down | No | `requestBuffer` |
| `/v1/orders/7` reaches the program unchanged, not as `/orders/7` | Yes | `HTTPRouteFilter` with a regex |
| A visitor jumps between copies of a program | Yes | Cookie based balancing |
| A 3 second limit became 30 seconds | Yes, as "best effort" | Set it back to 3 seconds |

The full list is in [docs/results](docs/results), the converter's own words in
[converter-warnings.txt](gates/new/converter-warnings.txt).

### Why the phone app broke

The old setup used one wildcard certificate for all names, which is normal. The converter writes one listener per name, all
with that certificate. Envoy Gateway sees certificates that overlap and turns HTTP/2 off, so that browsers do not reuse a
connection for the wrong name. gRPC only works over HTTP/2. Everything reports "healthy" and the web shop works, but the
phone app does not. The hint is in the listener's status, under `OverlappingTLSConfig`.

A [small patch for the converter](upstream) that warns about this is written and tested here. It is submitted as [pull request 437](https://github.com/kubernetes-sigs/ingress2gateway/pull/437) and waits for review.

## How it works

```mermaid
flowchart LR
  V[Shoppers] --> S["Street (HAProxy)<br/>decides the share"]
  S -->|100% to 0%| O["Old gate<br/>ingress-nginx"]
  S -->|0% to 100%| N["New gate<br/>Envoy Gateway"]
  O --> D["Demo shop<br/>and office"]
  N --> D
```

1. `scripts/up.sh` starts the shop and both gates in one local cluster.
2. `scripts/new-gate.sh converted`, then `tests/compare.py`: the converter alone.
3. `scripts/new-gate.sh fixed`, then `tests/compare.py --accepted tests/accepted.json`: with [our fixes](gates/new/fixes.yaml).
   Any new difference fails the run. So does an accepted one that disappears, or a visit that does not work on the old gate.
4. `shift/street.sh` and `shift/shift.py`: move shoppers over. Three failed trips among the last twenty send everyone back.

Needs docker, kind, kubectl, helm, openssl and Python with [requirements.txt](requirements.txt). The exact commands are in
[ci.yml](.github/workflows/ci.yml).

## Why it is done this way

- **Compare behaviour, not files.** Files that look right still broke the phone app.
- **Both gates run side by side**, so the way back is one setting and not a restore.
- **The street only passes connections on.** Certificates stay at the gates, and shifting needs no change in either.
- **Accepted differences are written down with a reason**, instead of being hidden by a softer test.
- **No new migration tool.** [swapsafe](https://github.com/tuan-nguyenduc/swapsafe) and
  [ingress-shift](https://github.com/dpuig/ingress-shift) already compare gates in general. This is one migration done to the end.

## What it does not show

- It ran on test clusters only, with a demo shop and a handful of shoppers. No real company, no heavy traffic.
- The doors were chosen by us to use common settings. 18 of 31 is not a statistic about other setups.
- One new gate was tested, Envoy Gateway. Others will differ in other places.
- During the shift both gates see the street's address, not the visitor's. The office door, which is open to one address
  only, needs PROXY protocol for that and was not part of the shift.
- The way back was quick because a simple mistake makes errors at once. A slow or rare fault would take longer to notice.
- The new 3 second limit covers the whole answer. The old one covered the pause between two pieces, so long downloads differ.
- The new upload limit holds each upload in memory first. Do not use it on doors with streaming or WebSocket.

## Credits

The shop is the [OpenTelemetry Demo](https://github.com/open-telemetry/opentelemetry-demo). The gates are
[ingress-nginx](https://github.com/kubernetes/ingress-nginx) 1.15.1 and [Envoy Gateway](https://github.com/envoyproxy/gateway)
1.10.1, the converter is [ingress2gateway](https://github.com/kubernetes-sigs/ingress2gateway) 1.2.0, the street is
[HAProxy](https://www.haproxy.org/). AI-assisted development.
