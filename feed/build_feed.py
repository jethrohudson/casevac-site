#!/usr/bin/env python3
"""CASEVAC reference-data feed: validate -> (only if content changed) publish -> sign.

    build_feed.py --built DIR --out data/v1 [--previous DIR] [--er-new FILE] [--sign]

  --built     directory written by pipeline/build_dataset.py (hospitals.json heliports.json dataset_meta.json)
  --out       the published folder (data/v1). Files are written here ONLY if validation passed and content changed.
  --previous  what to compare with (default: --out). Used for row-count +-10 %, id stability, change budget.
  --er-new    a freshly rebuilt er_entrances.json (weekly job). Without it, the previous er_entrances.json is
              carried forward (pruned to hospital ids that still exist). airmed.json is always carried forward
              (it is hand-verified from operator web pages; nothing here can refresh it).
  --sign      sign manifest.json with env CASEVAC_FEED_SIGNING_KEY (base64 of the 32-byte Ed25519 seed).

Exit codes: 0 = published or unchanged, 1 = validation failed (nothing written), 2 = usage / signing error.
Writes GITHUB_OUTPUT: changed=true|false.
"""
import argparse, base64, datetime, hashlib, json, math, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA = json.load(open(os.path.join(HERE, "schema.json")))
PUBKEY_B64 = open(os.path.join(HERE, "PUBLIC_KEY.txt")).read().strip()
DATA_FILES = ["hospitals.json", "heliports.json", "er_entrances.json", "airmed.json", "dataset_meta.json"]
MIN_ROWS = {"hospitals.json": 5500, "heliports.json": 5000}
COUNT_TOL = 0.10           # row counts may move at most +-10 % between runs
MAX_ID_LOSS = 0.10         # hospital ids that may vanish (field notes are keyed by id)
MAX_MOVED = 0.05           # share of hospitals that may move > 1 km (or change phone) in one run
TYPES = {bool: "bool", int: "int", float: "float", str: "str", type(None): "null", list: "list", dict: "dict"}

def sha(b): return hashlib.sha256(b).hexdigest()
def load(path): return json.load(open(path))
def rd(path): return open(path, "rb").read()
def meters(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a["la"], a["lo"], b["la"], b["lo"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(min(1, h)))

def coord_ok(la, lo):
    """50 states, DC, PR, USVI, Guam, CNMI, American Samoa, Palau, Aleutians west of the antimeridian."""
    if not isinstance(la, (int, float)) or not isinstance(lo, (int, float)) or isinstance(la, bool) or isinstance(lo, bool): return False
    if not (-15 <= la <= 72): return False
    return (-180 <= lo <= -64) or (128 <= lo <= 180)

def check_rows(name, doc):
    errs, sc = [], SCHEMA[name]
    if not isinstance(doc, dict) or doc.get("v") != sc["v"] or not isinstance(doc.get("rows"), list):
        return [f"{name}: expected top level {{'v': {sc['v']}, 'rows': [...]}}"]
    extra = set(doc) - set(sc["top_level_keys"]) - {"v", "rows"}
    if extra: errs.append(f"{name}: unexpected top-level keys {sorted(extra)}")
    ids = set()
    for i, r in enumerate(doc["rows"]):
        if not isinstance(r, dict): errs.append(f"{name}[{i}]: not an object"); continue
        miss = [k for k in sc["required"] if k not in r]
        if miss: errs.append(f"{name}[{r.get('id', i)}]: missing required {miss}")
        for k, v in r.items():
            if k not in sc["fields"]: errs.append(f"{name}[{r.get('id', i)}]: field '{k}' is not in the bundled schema")
            elif TYPES[type(v)] not in sc["fields"][k]: errs.append(f"{name}[{r.get('id', i)}]: field '{k}' has type {TYPES[type(v)]}, schema allows {sc['fields'][k]}")
        rid = r.get("id")
        if not isinstance(rid, str) or not rid: errs.append(f"{name}[{i}]: missing id")
        elif rid in ids: errs.append(f"{name}: duplicate id {rid}")
        ids.add(rid)
        if name in ("hospitals.json", "heliports.json") and not coord_ok(r.get("la"), r.get("lo")):
            errs.append(f"{name}[{rid}]: coordinate out of range ({r.get('la')}, {r.get('lo')})")
        if name == "airmed.json":
            for b in r.get("bases", []):
                if not coord_ok(b.get("lat"), b.get("lon")): errs.append(f"{name}[{rid}]: base coordinate out of range")
        if len(errs) > 25: break
    return errs

def check_er(doc, hospital_ids):
    sc, errs = SCHEMA["er_entrances.json"], []
    if not isinstance(doc, dict) or doc.get("v") != 1 or not isinstance(doc.get("e"), dict): return ["er_entrances.json: expected {'v':1,'e':{...}}"]
    extra = set(doc) - set(sc["top_level_keys"]) - {"v", "e"}
    if extra: errs.append(f"er_entrances.json: unexpected top-level keys {sorted(extra)}")
    for k, v in doc["e"].items():
        if not (isinstance(v, list) and len(v) == 3 and coord_ok(v[0], v[1]) and isinstance(v[2], int)): errs.append(f"er_entrances.json[{k}]: bad entry {v}")
        if k not in hospital_ids: errs.append(f"er_entrances.json[{k}]: unknown hospital id")
        if len(errs) > 25: break
    for k, v in doc.get("w", {}).items():
        if not coord_ok(v.get("la"), v.get("lo")): errs.append(f"er_entrances.json w[{k}]: bad coordinate")
    return errs

def count(name, doc): return len(doc["e"]) if name == "er_entrances.json" else len(doc["rows"])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--built", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--previous"); ap.add_argument("--er-new"); ap.add_argument("--sign", action="store_true")
    ap.add_argument("--allow-large-change", action="store_true")
    a = ap.parse_args()
    prev_dir = a.previous or a.out
    errs, info = [], []

    # ---- assemble the candidate set
    cand = {n: rd(os.path.join(a.built, n)) for n in ("hospitals.json", "heliports.json", "dataset_meta.json")}
    prev = {n: (rd(os.path.join(prev_dir, n)) if os.path.exists(os.path.join(prev_dir, n)) else None) for n in DATA_FILES}
    hosp = json.loads(cand["hospitals.json"]); hospital_ids = {r["id"] for r in hosp["rows"]}
    if a.er_new: er_doc = load(a.er_new)
    else:
        if prev["er_entrances.json"] is None: print("no er_entrances.json to carry forward"); sys.exit(1)
        er_doc = json.loads(prev["er_entrances.json"])
    orphans = [k for k in er_doc["e"] if k not in hospital_ids]
    if orphans:
        info.append(f"er_entrances: pruned {len(orphans)} entries whose hospital id no longer exists")
        er_doc["e"] = {k: v for k, v in er_doc["e"].items() if k in hospital_ids}
    cand["er_entrances.json"] = json.dumps(er_doc, separators=(",", ":"), ensure_ascii=False).encode()
    if prev["er_entrances.json"] is not None and not a.er_new and not orphans: cand["er_entrances.json"] = prev["er_entrances.json"]
    if prev["airmed.json"] is None: print("no airmed.json to carry forward"); sys.exit(1)
    cand["airmed.json"] = prev["airmed.json"]

    # ---- validate: schema, coordinates, counts, id stability, change budget
    docs = {n: json.loads(cand[n]) for n in ("hospitals.json", "heliports.json", "er_entrances.json", "airmed.json")}
    for n in ("hospitals.json", "heliports.json", "airmed.json"): errs += check_rows(n, docs[n])
    errs += check_er(docs["er_entrances.json"], hospital_ids)
    meta = json.loads(cand["dataset_meta.json"])
    if not isinstance(meta.get("sources"), dict) or "built" not in meta: errs.append("dataset_meta.json: missing sources/built")
    for n, mn in MIN_ROWS.items():
        if count(n, docs[n]) < mn: errs.append(f"{n}: {count(n, docs[n])} rows < minimum {mn}")
    baseline = {n: SCHEMA[n]["row_count"] for n in docs}
    for n in docs:
        old = json.loads(prev[n]) if prev[n] is not None else None
        ref = count(n, old) if old is not None else baseline[n]
        new = count(n, docs[n]); drift = abs(new - ref) / max(1, ref)
        info.append(f"{n}: {new} records (previous {ref}, {drift:+.1%} drift)")
        if drift > COUNT_TOL: errs.append(f"{n}: record count {new} vs previous {ref} moved {drift:.1%} (> {COUNT_TOL:.0%})")
    if prev["hospitals.json"] is not None and not errs:
        old = {r["id"]: r for r in json.loads(prev["hospitals.json"])["rows"]}
        lost = len(set(old) - hospital_ids) / max(1, len(old))
        info.append(f"hospital id stability: {len(set(old) - hospital_ids)} of {len(old)} previous ids gone ({lost:.1%})")
        if lost > MAX_ID_LOSS: errs.append(f"hospital ids: {lost:.1%} of previous ids disappeared (> {MAX_ID_LOSS:.0%})")
        both = [(old[r["id"]], r) for r in hosp["rows"] if r["id"] in old]
        moved = sum(1 for o, n in both if meters(o, n) > 1000) / max(1, len(both))
        phone = sum(1 for o, n in both if o.get("p") and n.get("p") and o["p"] != n["p"]) / max(1, len(both))
        info.append(f"change budget: {moved:.1%} moved >1 km, {phone:.1%} phone changes")
        if not a.allow_large_change and (moved > MAX_MOVED or phone > MAX_MOVED): errs.append(f"hospitals: change budget exceeded ({moved:.1%} moved, {phone:.1%} phone; max {MAX_MOVED:.0%})")
    for line in info: print("  " + line)
    if errs:
        print("VALIDATION FAILED - nothing published:"); [print("  -", e) for e in errs[:40]]
        set_output("changed", "false"); sys.exit(1)
    print("validation ok")

    # ---- changed? (dataset_meta alone never triggers a publish: it carries build dates that move every day)
    old_manifest = load(os.path.join(a.out, "manifest.json")) if os.path.exists(os.path.join(a.out, "manifest.json")) else None
    published = {f["name"]: f["sha256"] for f in old_manifest["files"]} if old_manifest else {}
    data_changed = [n for n in ("hospitals.json", "heliports.json", "er_entrances.json", "airmed.json") if published.get(n) != sha(cand[n])]
    if old_manifest and not data_changed:
        print("content unchanged - nothing to publish"); set_output("changed", "false"); return
    print("changed files:", data_changed or "(first publish)")

    # ---- manifest
    version = (old_manifest["version"] + 1) if old_manifest else 1
    files = [{"name": n, "sha256": sha(cand[n]), "bytes": len(cand[n])} for n in DATA_FILES]
    sources = sources_from(meta, docs)
    manifest = {"version": version, "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "sources": sources, "files": files}
    mbytes = (json.dumps(manifest, indent=1, ensure_ascii=False) + "\n").encode()
    sig = sign(mbytes) if a.sign else None
    os.makedirs(a.out, exist_ok=True)
    for n in DATA_FILES: open(os.path.join(a.out, n), "wb").write(cand[n])
    open(os.path.join(a.out, "manifest.json"), "wb").write(mbytes)
    if sig: open(os.path.join(a.out, "manifest.json.sig"), "w").write(sig)
    print(f"published version {version}", "(signed)" if sig else "(UNSIGNED)")
    set_output("changed", "true"); set_output("version", str(version))

def sources_from(meta, docs):
    s = meta["sources"]; t = s.get("trauma", {}); out = {}
    out["hifld_hospitals"] = {"as_of": s["hifld"]["dataAsOf"], "url": s["hifld"]["mirror"]}
    out["cms_hospital_general_information"] = {"as_of": s["cms"]["modified"], "url": s["cms"]["url"]}
    out["faa_nasr_heliports"] = {"as_of": s["faa"]["effective"], "url": s["faa"]["url"]}
    out["osm_er_entrances"] = {"as_of": s["osm"]["snapshot"], "url": "https://www.openstreetmap.org (via Overpass API)"}
    if "stroke" in s: out["cdc_stroke_centers"] = {"as_of": str(s["stroke"]["dataAsOf"]), "url": s["stroke"]["url"]}
    if t: out["trauma_levels"] = {"as_of": t["dataAsOf"], "url": t["url"]}
    out["er_entrances"] = {"as_of": docs["er_entrances.json"]["snapshot"], "url": "https://www.openstreetmap.org (OSM entrances) + hospital websites (see er_entrances.json w)"}
    out["air_ambulance_dispatch"] = {"as_of": docs["airmed.json"]["dataDate"], "url": "operator public web pages (each row cites its own sourceURL)"}
    return out

def sign(mbytes):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
    raw = os.environ.get("CASEVAC_FEED_SIGNING_KEY", "").strip()
    if not raw: print("CASEVAC_FEED_SIGNING_KEY is not set - refusing to publish"); sys.exit(2)
    try: seed = base64.b64decode(raw, validate=True); key = Ed25519PrivateKey.from_private_bytes(seed)
    except Exception: print("signing key is malformed - refusing to publish"); sys.exit(2)
    sig = key.sign(mbytes)
    try: Ed25519PublicKey.from_public_bytes(base64.b64decode(PUBKEY_B64)).verify(sig, mbytes)
    except Exception: print("signature does not verify against feed/PUBLIC_KEY.txt (wrong secret?) - refusing to publish"); sys.exit(2)
    return base64.b64encode(sig).decode()

def set_output(k, v):
    p = os.environ.get("GITHUB_OUTPUT")
    if p: open(p, "a").write(f"{k}={v}\n")

if __name__ == "__main__": main()
