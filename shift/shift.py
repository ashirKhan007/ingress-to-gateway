"""Moves shoppers from the old gate to the new one in steps, and sends them all back if visits start failing.

usage: shift.py --ca ca.pem [--break-at 50]
--break-at N breaks the new gate on purpose at that step, to see whether the way back works.
"""
import argparse
import csv
import io
import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "tests"))
from visits import Gate, buy

STEPS = [10, 25, 50, 100]
STEP_SECONDS = 15
SHOPPERS = 6
WINDOW = 20      # look at the last 20 shopping trips
TOO_MANY = 3     # this many failed trips among them sends everyone back

parser = argparse.ArgumentParser()
parser.add_argument("--ca", required=True)
parser.add_argument("--break-at", type=int)
parser.add_argument("--out", required=True)
options = parser.parse_args()
street = Gate("street", "127.0.0.1", None, 8443, options.ca)


def tell(command):
    with socket.create_connection(("127.0.0.1", 9999), 5) as connection:
        connection.sendall(command.encode() + b"\n")
        return b"".join(iter(lambda: connection.recv(65536), b"")).decode()


def share(new_percent):
    tell(f"set weight gates/new {new_percent}")
    tell(f"set weight gates/old {100 - new_percent}")


def connections():
    rows = csv.DictReader(io.StringIO(tell("show stat").lstrip("# ")))
    return {row["svname"]: int(row["stot"]) for row in rows if row["pxname"] == "gates" and row["svname"] in ("old", "new")}


trips, stop = [], threading.Event()  # (time, went well, what happened)


def shopper():
    while not stop.is_set():
        try:
            steps = buy(street)
            good = all(value in (200, True) for value in steps.values())
        except Exception as error:  # noqa: BLE001 - any failure is a failed trip
            steps, good = f"{type(error).__name__}: {error}", False
        trips.append((time.monotonic(), good, steps))
        time.sleep(0.2)


def bad_lately():
    return sum(not good for _, good, _ in trips[-WINDOW:])


def break_new_gate():
    """The kind of mistake a person makes: the shop's door points to a service that does not exist."""
    patch = [{"op": "replace", "path": "/spec/rules/1/backendRefs/0/name", "value": "frontend-typo"}]
    subprocess.run(["kubectl", "-n", "shop", "patch", "httproute", "old-link-shop-example-com", "--type", "json",
                    "-p", json.dumps(patch)], check=True, stdout=subprocess.DEVNULL)


share(0)
threads = [threading.Thread(target=shopper, daemon=True) for _ in range(SHOPPERS)]
for thread in threads:
    thread.start()
time.sleep(5)
report, sent_back = {"steps": []}, None
for percent in STEPS:
    before, first = connections(), len(trips)
    share(percent)
    broken = None
    if options.break_at == percent:
        time.sleep(3)
        break_new_gate()
        broken = time.monotonic()
    end = time.monotonic() + STEP_SECONDS
    while time.monotonic() < end and sent_back is None:
        if bad_lately() >= TOO_MANY:
            share(0)
            sent_back = time.monotonic()
        time.sleep(0.1)
    after, done = connections(), trips[first:]
    report["steps"].append({
        "new gate should get %": percent,
        "connections to new": after["new"] - before["new"], "connections to old": after["old"] - before["old"],
        "trips": len(done), "failed trips": sum(not good for _, good, _ in done)})
    print(json.dumps(report["steps"][-1]))
    if sent_back is not None:
        break

if sent_back is not None:
    # Trips that were already under way may still fail, so give them 3 seconds.
    time.sleep(13)
    late = [t for t in trips if t[0] > sent_back + 3]
    first_bad = min(t[0] for t in trips if not t[1])
    report["way back"] = {
        "seconds from first failed trip to everyone back": round(sent_back - first_bad, 1),
        "failed trips in all": sum(not good for _, good, _ in trips),
        "trips after the way back": len(late), "failed after the way back": sum(not good for _, good, _ in late)}
    if broken:
        report["way back"]["seconds from the mistake to everyone back"] = round(sent_back - broken, 1)
stop.set()
for thread in threads:
    thread.join(20)
report["trips"], report["failed trips"] = len(trips), sum(not good for _, good, _ in trips)
report["examples of failures"] = [steps for _, good, steps in trips if not good][:3]
print(json.dumps(report, indent=1))
Path(options.out).write_text(json.dumps(report, indent=1))

if options.break_at:
    good = sent_back is not None and report["way back"]["trips after the way back"] > 0 \
        and report["way back"]["failed after the way back"] == 0
else:
    good = sent_back is None and report["failed trips"] == 0
sys.exit(not good)
