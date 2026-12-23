"""Check an isolated candidate on loopback. Never follow redirects or use HTTP proxies."""
import argparse
from http.client import HTTPConnection, RemoteDisconnected
import json
import re
import time


def port_number(address):
    match = re.fullmatch(r"127\.0\.0\.1:([1-9][0-9]{0,4})", address)
    if not match or int(match[1]) > 65535:
        raise ValueError("Expected one Docker port on IPv4 loopback")
    return int(match[1])


def request(port, path, body=None):
    conn = HTTPConnection("127.0.0.1", port, timeout=4)
    try:
        if body is None:
            conn.request("GET", path)
        else:
            conn.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()


def check(address, revision, build):
    port = port_number(address)
    deadline = time.monotonic() + 90
    while True:
        try:
            status, data = request(port, "/actuator/health/readiness")
            if status == 200 and json.loads(data).get("status") == "UP":
                break
            if status != 503:
                raise RuntimeError("Unexpected readiness response")
        except (ConnectionError, TimeoutError, RemoteDisconnected):
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError("Readiness timeout")
        time.sleep(1)

    def get(path):
        code, payload = request(port, path)
        if code != 200:
            raise RuntimeError("Unavailable " + path)
        return payload

    if json.loads(get("/actuator/health/liveness")).get("status") != "UP":
        raise RuntimeError("Liveness failed")
    for file, marker in (("index.html", b"CloudOps"), ("app.js", b"/api/v1/overview"), ("styles.css", b".diagram")):
        if marker not in get("/console/" + file):
            raise RuntimeError("Missing console asset " + file)
    info = json.loads(get("/api/v1/overview"))
    if (info["service"], info["revision"], info["buildNumber"]) != ("cloudops-demo", revision, build):
        raise RuntimeError("Running build does not match candidate")
    if not info["live"] or not info["ready"] or len(info["minutes"]) != 30:
        raise RuntimeError("Invalid runtime snapshot")
    path = "/api/v1/orders/quote"
    status, data = request(port, path, {"items": [{"sku": "A", "unitPriceFen": 1299, "quantity": 2},
                                                 {"sku": "B", "unitPriceFen": 1, "quantity": 3}]})
    if status != 200 or json.loads(data) != {"totalFen": 2601, "totalQuantity": 5}:
        raise RuntimeError("Invalid quote")
    if request(port, path, {"items": []})[0] != 400:
        raise RuntimeError("Empty quote was not rejected")
    rows = json.loads(get("/api/v1/overview"))["minutes"]
    if not all(sum(row[k] for row in rows) >= 1 for k in ("success", "rejected")):
        raise RuntimeError("Missing quote telemetry")
    if b"http_server_requests_seconds" not in get("/actuator/prometheus"):
        raise RuntimeError("HTTP metrics missing")
    print("CANDIDATE_OK build=matched probes=up console=ok quote=2601 rejected=400 metrics=ok")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("address")
    parser.add_argument("--revision", required=True)
    parser.add_argument("--build", required=True)
    args = parser.parse_args()
    check(args.address, args.revision, args.build)
