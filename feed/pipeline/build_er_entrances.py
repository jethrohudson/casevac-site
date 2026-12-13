#!/usr/bin/env python3
"""Build 36/37: bundled ER-entrance index (EPMedRoute/Resources/Data/er_entrances.json).

Input: one or more Overpass JSON dumps (see fetch query below) + the bundled hospitals.json.
Output: {"v":1,"snapshot":"YYYY-MM-DD","e":{"<hospital id>":[lat,lon,osmID]}}, plus a coverage
report on stdout. Rules (no guessing; an entrance we can't tie to ONE hospital is dropped):
  * Accepted tags: emergency=emergency_ward_entrance (OSM's ER-entrance tag), or an entrance/door
    node whose name says Emergency / ER / Ambulance / Trauma (and not exit / fire / staff).
    NOT accepted: entrance=emergency alone (in OSM that is an emergency EXIT / fire door).
  * Within 350 m of the hospital point: accepted (same rule as tools/build_dataset.py "ere").
  * 350-700 m (big campuses): only if this hospital is the nearest hospital to the entrance and
    every other hospital is at least 1.5x farther away.
  * Several candidates: walk-in ER entrances beat ambulance-only bays (a private vehicle drops a
    patient at the walk-in door), then the nearest to the hospital point.
  * Hospitals whose hospitals.json row already has "ere" are skipped (the app uses that first).
Fetch (per bbox, Overpass):
  [out:json];(nwr["emergency"="emergency_ward_entrance"](bbox);
   node["entrance"]["name"~"emergency|ambulance|trauma",i](bbox);node["door"]["name"~"emergency|ambulance",i](bbox););out center tags;
Build 37 adds (fetch: tools/fetch_er_osm.sh, around every OSM hospital, 450 m):
  * entrance nodes tagged emergency=yes whose name is not exit / fire / staff ("emergency" key on an
    entrance = an ER door in US mapping; unnamed ones are accepted only within 200 m);
  * healthcare=emergency_ward nodes / areas and buildings named "Emergency Department / Room /
    Center", "ER", "ED" that are part of a hospital campus (NOT tagged amenity=hospital / clinic,
    which would be a separate freestanding ER or urgent care). Area -> its centre.
  Still NOT accepted: service roads ("Emergency Room Access" may serve a closed or psychiatric ER),
  ambulance-only bays / entryways, parking, heliports, freestanding ERs, vets, dental, psychiatric.
  * --website FILE: curated ER entrances published on a hospital's OWN website, geocoded with
    OpenStreetMap (Nominatim / OSM intersection). Written to "w" with source URL. OSM wins.
Usage: python3 tools/build_er_entrances.py OUT.json SNAPSHOT_DATE [--website FILE] raw1.json [raw2.json ...]
"""
import json, math, re, sys, collections
out_path, snapshot, raws = sys.argv[1], sys.argv[2], sys.argv[3:]
website = {}
if raws and raws[0] == "--website":
    website = json.load(open(raws[1])); raws = raws[2:]
import os
H = json.load(open(os.environ.get("EP_HOSPITALS", "EPMedRoute/Resources/Data/hospitals.json")))["rows"]
def hav(a, b, c, d):
    R = 6371008.8; p1, p2 = math.radians(a), math.radians(c); dp = p2 - p1; dl = math.radians(d - b)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(min(1, math.sqrt(h)))
NAME_OK = re.compile(r"\b(emergency|e\.?r\.?|ambulance|trauma)\b", re.I)
NAME_BAD = re.compile(r"\b(exit|fire|staff|employee|only exit|stair)\b", re.I)
NON_ACUTE = re.compile(r"\b(psychiatric|behavio(u)?ral|mental|rehab(ilitation)?|long term|ltach?|hospice|nursing|skilled)\b", re.I)
GENERIC = set("hospital hospitals medical center centre ctr med health healthcare system systems the of at and a an inc llc campus main regional hosp s st saint mc network services care building bldg emergency emergencies er ed trauma ambulance entrance room department dept bay drop off entry adult".split())
def words(n): return set(w for w in re.findall(r"[a-z0-9]+", n.lower().replace("'", "").replace("\u2019", "")) if len(w) > 1 and not w.isdigit())
def extras(n): return words(n) - GENERIC
def distinctive(n): return words(n) - GENERIC
PEDS = re.compile(r"\b(children'?s?|child|pediatric|pediatrics|kids|peds)\b", re.I)
ED_NAME = re.compile(r"^(emergency( (department|room|center|centre|dept|entrance))?|er|ed|adult emergency( department)?|emergency department entrance)$|\b(emergency (department|room|dept))\b", re.I)
NOT_ED = re.compile(r"\b(psychiatric|behavio(u)?ral|mental|veterinary|animal|pet|dental|urgent|clinic|management|communications?|shelter|heliport|helipad|training|services building|vehicle|generator|exit)\b", re.I)
cands, seen = [], set()
def load(r):
    try: return json.load(open(r)).get("elements", [])
    except Exception: print(f"skipped (not Overpass JSON): {r}", file=sys.stderr); return []
for r in raws:
    for e in load(r):
        if (e["type"], e["id"]) in seen: continue
        seen.add((e["type"], e["id"]))
        t = e.get("tags", {}); la = e.get("lat", e.get("center", {}).get("lat")); lo = e.get("lon", e.get("center", {}).get("lon"))
        if la is None: continue
        name = t.get("name", "") + " " + t.get("description", "")
        nm = t.get("name", "").strip()
        if t.get("emergency") == "emergency_ward_entrance": kind = "ward"
        elif ("entrance" in t or "door" in t) and NAME_OK.search(name) and not NAME_BAD.search(name): kind = "named"
        elif e["type"] == "node" and "entrance" in t and t.get("emergency") == "yes" and nm and NAME_OK.search(nm) \
                and t.get("entrance") not in ("garage", "service", "exit", "emergency") and not NAME_BAD.search(name) and not NOT_ED.search(name): kind = "emyes"
        elif (t.get("healthcare") == "emergency_ward" or ("building" in t and nm and ED_NAME.search(nm))) \
                and t.get("amenity") not in ("hospital", "clinic", "doctors") and t.get("healthcare") not in ("hospital", "clinic") \
                and "highway" not in t and t.get("amenity") != "parking" and not NOT_ED.search(name) and not re.search(r"ambulance", name, re.I): kind = "edarea"
        else: continue
        amb = bool(re.search(r"ambulance", name, re.I)) or t.get("access") in ("emergency", "private") or t.get("ambulance") == "only"
        cands.append({"lat": la, "lon": lo, "id": e["id"], "kind": kind, "amb": amb, "type": e["type"], "name": nm})
grid = collections.defaultdict(list)
for i, h in enumerate(H): grid[(math.floor(h["la"] * 20), math.floor(h["lo"] * 20))].append(i)
def near_h(la, lo):
    out = []
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            for i in grid.get((math.floor(la * 20) + dy, math.floor(lo * 20) + dx), []):
                out.append((hav(la, lo, H[i]["la"], H[i]["lo"]), i))
    return sorted(out)
by_h = collections.defaultdict(list); stats = collections.Counter()
for c in cands:
    ns = near_h(c["lat"], c["lon"])
    if not ns: stats["no hospital within ~5 km"] += 1; continue
    d0, i0 = ns[0]
    for d, i in ns:
        if d > 700: break
        # A children's hospital's ER and an adult ER on one campus are different doors: a named
        # feature must match the hospital (pediatric <-> pediatric) or it is not used for it.
        if c["name"] and bool(PEDS.search(c["name"])) != bool(PEDS.search(H[i]["n"])): stats["skipped: pediatric/adult mismatch"] += 1; continue
        if not c["name"] and c["kind"] == "edarea": continue
        # Psychiatric / rehab / long-term rows never take a neighbour's ER door.
        if NON_ACUTE.search(H[i]["n"]): stats["skipped: non-acute hospital row"] += 1; continue
        # A name with its own words ("Duke University Hospital Emergency Room") belongs to the
        # hospital it names: accepted for this hospital only if it shares one of its distinctive
        # words, or this is the nearest hospital and every other one is >= 1.5x farther.
        ex = extras(c["name"]) if c["name"] else set()
        if ex and not (ex & distinctive(H[i]["n"])) and not (i == i0 and (len(ns) == 1 or ns[1][0] >= 1.5 * d0)):
            stats["skipped: named for another hospital"] += 1; continue
        if d <= 350: by_h[i].append((c, d, "350")); continue
        if i == i0 and (len(ns) == 1 or ns[1][0] >= 1.5 * d0): by_h[i].append((c, d, "700"))
entries, tiers = {}, collections.Counter()
for i, lst in by_h.items():
    h = H[i]
    if h.get("ere"): stats["already in hospitals.json"] += 1; continue
    rank = {"ward": 0, "named": 1, "emyes": 1, "edarea": 3}
    lst.sort(key=lambda x: (x[0]["amb"], rank[x[0]["kind"]], x[1]))
    c, d, tier = lst[0]
    entries[h["id"]] = [round(c["lat"], 6), round(c["lon"], 6), c["id"]]
    tiers[(tier, c["kind"])] += 1
# Hospital-website entrances (curated, with source URL): only where OSM has nothing, within 700 m.
byid = {h["id"]: h for h in H}; w_out = {}
for hid, w in sorted(website.items()):
    h = byid.get(hid)
    if not h: stats["website: unknown hospital id"] += 1; continue
    if h.get("ere") or hid in entries: stats["website: OSM already has one"] += 1; continue
    d = hav(w["la"], w["lo"], h["la"], h["lo"])
    if d > 700: stats["website: > 700 m, dropped"] += 1; continue
    w_out[hid] = {"la": round(w["la"], 7), "lo": round(w["lo"], 7), "src": "hospital website + OSM geocode", "url": w["url"], "addr": w["addr"]}
    tiers[("web", "site")] += 1
doc = {"v": 1, "snapshot": snapshot, "e": dict(sorted(entries.items()))}
if w_out: doc["w"] = w_out
json.dump(doc, open(out_path, "w"), separators=(",", ":"))
er_capable = [h for h in H if h.get("er") or h.get("tl") or h.get("tp")]
have = sum(1 for h in er_capable if h.get("ere") or h["id"] in entries or h["id"] in w_out)
l12 = [h for h in er_capable if h.get("tl") in (1, 2)]
l12e = sum(1 for h in l12 if h.get("ere") or h["id"] in entries or h["id"] in w_out)
print(f"candidates: {len(cands)}  new entrances: {len(entries)}  tiers: {dict(tiers)}  {dict(stats)}")
print(f"coverage of ER-capable hospitals: {have}/{len(er_capable)} ({100*have/len(er_capable):.1f}%) "
      f"[hospitals.json ere: {sum(1 for h in er_capable if h.get('ere'))}, OSM index: {sum(1 for h in er_capable if h['id'] in entries)}, website: {sum(1 for h in er_capable if h['id'] in w_out)}]")
print(f"Level I/II (adult): {l12e}/{len(l12)} ({100*l12e/max(1,len(l12)):.1f}%)")
