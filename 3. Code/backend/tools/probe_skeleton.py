"""Which leaves can the schema NOT fill by itself? Those are the caller's job."""
import json, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from app.normalise.skeleton import skeleton, MissingValue

root = json.load(open("reference/ci.schema.json", encoding="utf-8"))
acc = root["properties"]["accounts"]["items"]

h = acc["properties"]["holdings"]["items"]
lot = h["properties"]["lots"]["items"]
for name, node in (("ACCOUNT", acc), ("HOLDING", h), ("LOT", lot)):
    given, needed = {}, []
    for _ in range(80):
        try:
            out = skeleton(node, root, given)
            break
        except MissingValue as e:
            p = str(e).split(":")[0].strip("'\" ")
            needed.append(p); given[p] = "<<SUPPLY>>"
    else:
        print("did not converge"); sys.exit(1)
    print(name, "needs", len(needed), "supplied leaves:")
    for p in needed: print("   ", p)
    print("\nskeleton keys:", list(out))
    
