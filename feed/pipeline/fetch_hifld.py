#!/usr/bin/env python3
"""Download HIFLD Hospitals (archived HIFLD Open layer) from a public ArcGIS mirror into raw/hifld_hospitals.json."""
import json, sys, time, urllib.request, urllib.parse
MIRRORS = [
    "https://mapservices.pasda.psu.edu/server/rest/services/pasda/HIFLD_FEMA/MapServer/51",
    "https://maps.nccs.nasa.gov/mapping/rest/services/hifld_open/public_health/FeatureServer/0",
]
def get(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "ep-medroute-dataset-builder"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)
def fetch(base):
    total = get(base + "/query?where=1%3D1&returnCountOnly=true&f=json")["count"]
    out, offset, page = [], 0, 1000
    while offset < total:
        q = urllib.parse.urlencode({"where": "1=1", "outFields": "*", "returnGeometry": "false",
             "orderByFields": "OBJECTID", "resultOffset": offset, "resultRecordCount": page, "f": "json"})
        d = get(base + "/query?" + q)
        feats = d.get("features", [])
        if not feats: raise RuntimeError(f"empty page at {offset}: {str(d)[:200]}")
        out += [f["attributes"] for f in feats]
        offset += len(feats); print(f"  {offset}/{total}", file=sys.stderr)
    return out
if __name__ == "__main__":
    for base in MIRRORS:
        try:
            print("Trying", base, file=sys.stderr)
            rows = fetch(base)
            json.dump({"source": base, "retrieved": time.strftime("%Y-%m-%d"), "rows": rows},
                      open("raw/hifld_hospitals.json", "w"))
            print(f"Saved {len(rows)} rows", file=sys.stderr); break
        except Exception as e:
            print("  failed:", e, file=sys.stderr)
    else:
        sys.exit("All mirrors failed")
