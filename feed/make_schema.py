#!/usr/bin/env python3
"""One-off: derive the schema of the app's bundled files (field -> JSON types, required fields) into feed/schema.json.
usage: make_schema.py <dir with the bundled hospitals.json heliports.json er_entrances.json airmed.json>"""
import collections, json, os, sys
d = sys.argv[1]; out = {}
for name in ("hospitals", "heliports", "airmed"):
    doc = json.load(open(os.path.join(d, name + ".json")))
    rows = doc["rows"]; types = collections.defaultdict(set); cnt = collections.Counter()
    for r in rows:
        for k, v in r.items():
            types[k].add({bool: "bool", int: "int", float: "float", str: "str", type(None): "null", list: "list", dict: "dict"}[type(v)]); cnt[k] += 1
    # an int is acceptable where the bundled data has float and vice versa (JSON has one number type)
    fields = {k: sorted(("int", "float") if ("int" in t or "float" in t) and (t - {"null"}) <= {"int", "float"} and not t - {"null", "int", "float"} else t) for k, t in types.items()}
    for k, t in list(fields.items()):
        if "int" in t or "float" in t: fields[k] = sorted(set(t) | {"int", "float"})
    out[name + ".json"] = {"top_level_keys": sorted(k for k in doc if k != "rows"), "v": doc.get("v"), "row_count": len(rows),
                           "required": sorted(k for k, c in cnt.items() if c == len(rows)), "fields": fields}
e = json.load(open(os.path.join(d, "er_entrances.json")))
out["er_entrances.json"] = {"top_level_keys": sorted(k for k in e if k != "e"), "v": e.get("v"), "row_count": len(e["e"]), "entry_len": 3}
json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.json"), "w"), indent=1, sort_keys=True)
print({k: (v["row_count"], len(v.get("fields", {}))) for k, v in out.items()})
