"""Sends every visit to both gates and lists where the answers differ.

usage: compare.py --address IP --ca ca.pem --out results.json [--accepted accepted.json]
With --accepted, any difference that is not listed there (or listed but gone) fails the run.
"""
import argparse
import json
import sys

from visits import VISITS, Gate

parser = argparse.ArgumentParser()
parser.add_argument("--address", required=True)
parser.add_argument("--ca", required=True)
parser.add_argument("--out", required=True)
parser.add_argument("--accepted")
options = parser.parse_args()

old = Gate("old", options.address, 30080, 30443, options.ca)
new = Gate("new", options.address, 31080, 31443, options.ca)


def run(visit, gate):
    try:
        return visit(gate)
    except Exception as error:  # noqa: BLE001 - one broken visit must not hide the others
        return {"failed": f"{type(error).__name__}: {error}"}


results, different, broken = {}, [], []
for name, visit in VISITS.items():
    before, after = run(visit, old), run(visit, new)
    if "failed" in before or str(before.get("status")).startswith("no answer"):
        broken.append(name)  # two gates failing in the same way are not "the same"
    same = before == after
    results[name] = {"same": same, "old": before, "new": after}
    print(f"{'same     ' if same else 'DIFFERENT'} {name}")
    if not same:
        different.append(name)
    for gate, answer in (("old", before), ("new", after)) if not same else (("both", before),):
        print(f"            {gate}: {json.dumps(answer)}")

print(f"\n{len(VISITS)} visits, {len(different)} different")
with open(options.out, "w") as file:
    json.dump(results, file, indent=1)

if broken:
    sys.exit(f"these visits do not even work on the old gate, so they prove nothing: {broken}")

if options.accepted:
    with open(options.accepted) as file:
        accepted = json.load(file)
    surprise, gone = set(different) - set(accepted), set(accepted) - set(different)
    print("not accepted:", sorted(surprise), "\nlisted but no longer different:", sorted(gone))
    sys.exit(bool(surprise or gone))
