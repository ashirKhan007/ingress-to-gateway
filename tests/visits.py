"""The same visits, sent to one gate at a time. Each returns what the visitor and the shop saw."""
import base64
import http.client
import json
import socket
import ssl
import subprocess
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

SHOP, OFFICE, API, GRPC = "shop.example.com", "office.example.com", "api.example.com", "grpc.example.com"
PASSWORD = {"Authorization": "Basic " + base64.b64encode(b"sara:open-sesame").decode()}


class Gate:
    def __init__(self, name, address, http_port, https_port, ca):
        self.name, self.address, self.http_port, self.https_port, self.ca = name, address, http_port, https_port, ca
        self.tls = ssl.create_default_context(cafile=ca)

    def send(self, host, path="/", method="GET", headers=None, body=None, plain=False, sni=None, timeout=15):
        raw = socket.create_connection((self.address, self.http_port if plain else self.https_port), timeout)
        try:
            sock = raw if plain else self.tls.wrap_socket(raw, server_hostname=sni or host)
            connection = http.client.HTTPConnection(host)
            connection.sock = sock
            try:
                connection.request(method, path, body, headers or {})
            except (BrokenPipeError, ConnectionResetError):
                pass  # an upload can be refused before all of it is sent; the answer is still there
            answer = connection.getresponse()
            return answer.status, {k.lower(): v for k, v in answer.getheaders()}, answer.read()
        finally:
            raw.close()


def seen(gate, host, path="/", keep=(), upstream=(), **options):
    """Status, some answer headers, and some of what the program behind the gate received."""
    try:
        status, headers, body = gate.send(host, path, **options)
    except (OSError, http.client.HTTPException) as error:
        return {"status": f"no answer ({type(error).__name__})"}
    result = {"status": status}
    result.update({name: headers.get(name) for name in ("location", *keep)})
    if status == 200 and upstream:
        got = json.loads(body)
        for name in upstream:
            result["program saw " + name] = got[name] if name in got else got["headers"].get(name)
    return {k: v for k, v in result.items() if v is not None}


def buy(gate):
    """Look, fill the cart, pay. A real order in the demo shop."""
    who, steps = str(uuid.uuid4()), {}
    json_headers = {"Content-Type": "application/json"}
    steps["home"] = gate.send(SHOP)[0]
    status, _, body = gate.send(SHOP, "/api/products?currencyCode=USD")
    steps["products"] = status
    product = json.loads(body)[0]["id"]
    item = {"userId": who, "item": {"productId": product, "quantity": 1}}
    steps["cart"] = gate.send(SHOP, "/api/cart", "POST", json_headers, json.dumps(item))[0]
    order = {
        "userId": who, "email": "sara@example.com", "userCurrency": "USD",
        "address": {"streetAddress": "1 Main St", "city": "Springfield", "state": "IL", "country": "US", "zipCode": "62701"},
        "creditCard": {"creditCardNumber": "4432801561520454", "creditCardCvv": 672,
                       "creditCardExpirationYear": 2039, "creditCardExpirationMonth": 1},
    }
    status, _, body = gate.send(SHOP, "/api/checkout?currencyCode=USD", "POST", json_headers, json.dumps(order))
    steps["pay"] = status
    steps["got an order number"] = status == 200 and bool(json.loads(body).get("orderId"))
    return steps


def stranger(gate):
    """Same request with the right password, from an address that is not allowed."""
    command = ["docker", "run", "--rm", "--network", "kind", "curlimages/curl:8.16.0", "-sk", "-o", "/dev/null",
               "-w", "%{http_code}", "--max-time", "10", "-H", "Authorization: " + PASSWORD["Authorization"],
               "--connect-to", f"{OFFICE}:443:{gate.address}:{gate.https_port}", f"https://{OFFICE}/orders"]
    return {"status": int(subprocess.run(command, check=False, capture_output=True, text=True).stdout or 0)}


def login_flood(gate):
    with ThreadPoolExecutor(20) as pool:
        answers = Counter(pool.map(lambda _: gate.send(API, "/login")[0], range(60)))
    refused = [status for status in answers if status != 200]
    return {"some refused": bool(refused), "refused with": refused}


def same_copy(gate):
    _, headers, _ = gate.send(OFFICE, "/orders", headers=PASSWORD)
    cookie = headers.get("set-cookie", "").split(";")[0]
    more = {**PASSWORD, "Cookie": cookie} if cookie else PASSWORD
    copies = set()
    for _ in range(20):
        status, _, body = gate.send(OFFICE, "/orders", headers=more)
        copies.add(json.loads(body)["pod"] if status == 200 else status)
    return {"stays with one copy": len(copies) == 1, "cookie": cookie.split("=")[0]}


def phone_app(gate):
    import grpc
    from grpc_health.v1 import health_pb2, health_pb2_grpc
    with open(gate.ca, "rb") as file:
        credentials = grpc.ssl_channel_credentials(file.read())
    name = (("grpc.ssl_target_name_override", GRPC), ("grpc.default_authority", GRPC))
    with grpc.secure_channel(f"{gate.address}:{gate.https_port}", credentials, name) as channel:
        try:
            reply = health_pb2_grpc.HealthStub(channel).Check(health_pb2.HealthCheckRequest(), timeout=10)
            return {"answer": health_pb2.HealthCheckResponse.ServingStatus.Name(reply.status)}
        except grpc.RpcError as error:
            return {"answer": error.code().name}


def fast_browser(gate):
    """Offers HTTP/2, as every browser does, and reports what the gate picks."""
    tls = ssl.create_default_context(cafile=gate.ca)
    tls.set_alpn_protocols(["h2", "http/1.1"])
    with socket.create_connection((gate.address, gate.https_port), 10) as raw, tls.wrap_socket(raw, server_hostname=SHOP) as sock:
        return {"picked": sock.selected_alpn_protocol()}


def upload(host, path, size, **headers):
    return lambda gate: seen(gate, host, path, method="POST", body=b"x" * size, headers=headers)


PARTNER = {"Origin": "https://partner.example.net"}
CORS = ("access-control-allow-origin", "access-control-allow-credentials", "access-control-allow-methods")
ASK = {"Access-Control-Request-Method": "POST"}

VISITS = {
    "Buy something": buy,
    "Open the shop without https": lambda g: seen(g, SHOP, "/cart?a=1", plain=True),
    "Browser is told to always use https": lambda g: seen(g, SHOP, keep=["strict-transport-security"]),
    "Browser offers HTTP/2": fast_browser,
    "Old leaflet link": lambda g: seen(g, SHOP, "/basket"),
    "Old leaflet link with a question part": lambda g: seen(g, SHOP, "/basket?from=leaflet"),
    "Office front page": lambda g: seen(g, OFFICE, headers=PASSWORD),
    "Office without a password": lambda g: seen(g, OFFICE, "/orders", keep=["www-authenticate"]),
    "Office with a wrong password": lambda g: seen(g, OFFICE, "/orders", headers={"Authorization": "Basic c2FyYTpub3Bl"}),
    "Office with the right password": lambda g: seen(g, OFFICE, "/orders", headers=PASSWORD, upstream=["path"]),
    "Office, right password, network not allowed": stranger,
    "Office sends 1.5 MB": upload(OFFICE, "/files", 1_500_000, **PASSWORD),
    "Office keeps a visitor on one copy": same_copy,
    "Partner asks for order 7": lambda g: seen(g, API, "/v1/orders/7?full=1", upstream=["path"]),
    "Partner writes /V1/ in capitals": lambda g: seen(g, API, "/V1/orders/7", upstream=["path"]),
    "Partner writes a double slash": lambda g: seen(g, API, "/v1//orders//7", upstream=["path"]),
    "Partner sends %2F inside a name": lambda g: seen(g, API, "/v1/files/a%2Fb", upstream=["path"]),
    "Partner sends a header with an underscore":
        lambda g: seen(g, API, "/v1/orders", headers={"partner_id": "42"}, upstream=["partner_id"]),
    "Partner sends 1.5 MB": upload(API, "/v1/files", 1_500_000),
    "Partner sends 3 MB": upload(API, "/v1/files", 3_000_000),
    "Partner waits 5 seconds for an answer": lambda g: seen(g, API, "/v1/report?wait=5"),
    "Partner's browser asks first": lambda g: seen(g, API, "/v1/orders", method="OPTIONS", headers=PARTNER | ASK, keep=CORS),
    "Partner's browser calls": lambda g: seen(g, API, "/v1/orders", headers=PARTNER, keep=CORS[:2]),
    "Unknown site's browser calls":
        lambda g: seen(g, API, "/v1/orders", headers={"Origin": "https://evil.example"}, keep=CORS[:2]),
    "Visitor lies about their address": lambda g: seen(
        g, API, "/v1/orders", headers={"X-Forwarded-For": "6.6.6.6", "X-Real-IP": "6.6.6.6"},
        upstream=["x-forwarded-for", "x-real-ip"]),
    "What else the program is told": lambda g: seen(
        g, API, "/v1/orders", upstream=["host", "x-forwarded-proto", "x-forwarded-host", "x-forwarded-port", "x-forwarded-scheme",
                                       "x-scheme"]),
    "Login address with more behind it": lambda g: seen(g, API, "/login-old"),
    "Page that no door has": lambda g: seen(g, API, "/nothing"),
    "60 login tries at once": login_flood,
    "Name that no door has": lambda g: seen(g, "other.example.com", sni=SHOP),
    "Phone app asks for products": phone_app,
}
