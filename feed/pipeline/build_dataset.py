#!/usr/bin/env python3
"""
Convert raw public sources (see fetch_sources.sh) into compact bundled JSON for CASEVAC.

Outputs (in ../EPMedRoute/Resources/Data/):
  hospitals.json  - emergency-capable hospitals, pre-sorted by 1-degree grid cell
  heliports.json  - every operational FAA-registered heliport, pre-sorted by grid cell
  dataset_meta.json - sources, dates, licenses, coverage counts

Rule: NEVER invent values. A field is filled only when a source states it; otherwise it is null.
"""
import csv, json, math, os, re, sys, time, collections

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "raw")
# EP_DATA_OUT lets the daily GitHub Action build into a publish folder instead of the app bundle.
OUT = os.environ.get("EP_DATA_OUT") or os.path.join(HERE, "..", "EPMedRoute", "Resources", "Data")
os.makedirs(OUT, exist_ok=True)
NA = {"", "NOT AVAILABLE", "N/A", "NONE", None}

def clean(v):
    if v is None: return None
    if isinstance(v, (int, float)): return v
    v = str(v).strip()
    return None if v.upper() in NA else v

def hav_m(a, b, c, d):
    p = math.pi / 180
    x = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742000 * math.asin(math.sqrt(x))

def ms_to_date(ms):
    if not ms or ms < 0: return None
    return time.strftime("%Y-%m-%d", time.gmtime(ms / 1000))

STOP = set("THE OF AND AT INC LLC HOSPITAL HOSPITALS MEDICAL CENTER CENTRE HEALTH HEALTHCARE SYSTEM SYSTEMS "
           "REGIONAL MEMORIAL COMMUNITY GENERAL CAMPUS HELIPORT HELISTOP HELIPAD HELI PAD ST SAINT MED CTR HOSP "
           "RGNL REGL MEML COUNTY UNIVERSITY UNIV".split())
def tokens(s):
    s = re.sub(r"[^A-Z0-9 ]", " ", (s or "").upper().replace("ST.", "SAINT"))
    return {t for t in s.split() if t not in STOP and len(t) > 1}

ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5}

def parse_trauma(raw):
    """Return (adult_or_unspecified_level, adult_explicit, pediatric_level, other_designation).
    Levels come ONLY from explicit 'LEVEL <roman>' text. Anything else is kept verbatim as 'other'."""
    raw = clean(raw)
    if not raw: return None, False, None, None
    general = adult_explicit = peds = None
    other = []
    for seg in re.split(r"[,/]", raw.upper()):
        seg = seg.strip()
        if not seg: continue
        m = re.search(r"LEVEL\s+(IV|V|I{1,3})\b", seg)
        if "REHAB" in seg or not m:
            other.append(seg); continue
        lvl = ROMAN[m.group(1)]
        if "PEDIATRIC" in seg:
            peds = lvl if peds is None else min(peds, lvl)
        else:
            general = lvl if general is None else min(general, lvl)
            if "ADULT" in seg: adult_explicit = True
    # "LEVEL II / PEDIATRIC": pediatric capability with no stated level -> keep as text only
    return general, bool(adult_explicit), peds, (", ".join(other) if other else None)

# ---------- 1. HIFLD ----------
hifld = json.load(open(os.path.join(RAW, "hifld_hospitals.json")))
H = hifld["rows"]
hifld_src_date = max(ms_to_date(r.get("SOURCEDATE")) or "" for r in H)

# ---------- 2. CMS ----------
cms_meta = {}
try: cms_meta = json.load(open(os.path.join(RAW, "cms_hgi_meta.json")))
except Exception: pass
cms_by_zip = collections.defaultdict(list)
for r in csv.DictReader(open(os.path.join(RAW, "cms_hgi.csv"), encoding="utf-8-sig")):
    cms_by_zip[(r["ZIP Code"] or "")[:5].zfill(5)].append(r)

def street_no(a):
    m = re.match(r"\s*(\d+)", a or ""); return m.group(1) if m else None

ABBR = {"STREET": "ST", "AVENUE": "AVE", "DRIVE": "DR", "ROAD": "RD", "BOULEVARD": "BLVD", "HIGHWAY": "HWY",
        "SOUTH": "S", "NORTH": "N", "EAST": "E", "WEST": "W", "PARKWAY": "PKWY", "LANE": "LN", "PLACE": "PL"}
def norm_addr(a):
    a = re.sub(r"[^A-Z0-9 ]", " ", (a or "").upper())
    a = a.split(" PO BOX")[0]
    return " ".join(ABBR.get(t, t) for t in a.split())
def digits(p): return re.sub(r"\D", "", p or "")[-10:]

def match_cms(h):
    """Match a HIFLD hospital to a CMS row in the same ZIP by name, phone or street address.
    Returns None rather than guessing."""
    cands = cms_by_zip.get(str(h.get("ZIP") or "")[:5].zfill(5), [])
    best, bs = None, 0.0
    ht, hn = tokens(h["NAME"]) | tokens(h.get("ALT_NAME")), street_no(h.get("ADDRESS"))
    ha, hp = norm_addr(h.get("ADDRESS")), digits(h.get("TELEPHONE"))
    for c in cands:
        ct = tokens(c["Facility Name"])
        j = len(ht & ct) / max(1, len(ht | ct))
        same_no = hn is not None and hn == street_no(c["Address"])
        same_addr = bool(ha) and ha == norm_addr(c["Address"])
        same_phone = len(hp) == 10 and hp == digits(c["Telephone Number"])
        score = j + (0.5 if same_no else 0) + (0.6 if same_addr else 0) + (0.6 if same_phone else 0)
        ok = j >= 0.5 or (same_no and j >= 0.2) or same_addr or same_phone or (same_no and len(cands) == 1)
        if ok and score > bs: best, bs = c, score
    return best

# ---------- 3. FAA heliports ----------
cycle = open(os.path.join(RAW, "nasr_cycle.txt")).read().strip()
apt = os.path.join(RAW, "apt")
base = {r["SITE_NO"]: r for r in csv.DictReader(open(os.path.join(apt, "APT_BASE.csv"), encoding="latin-1"))
        if r["SITE_TYPE_CODE"] == "H" and r["ARPT_STATUS"] == "O"}
pads = collections.defaultdict(list)
for r in csv.DictReader(open(os.path.join(apt, "APT_RWY.csv"), encoding="latin-1")):
    if r["SITE_NO"] in base: pads[r["SITE_NO"]].append(r)
roof_rmk = set()
for r in csv.DictReader(open(os.path.join(apt, "APT_RMK.csv"), encoding="latin-1")):
    if r["SITE_NO"] in base and re.search(r"\bROOF\s?-?TOP\b", r["REMARK"].upper()) and "WIND" not in r["REMARK"].upper():
        roof_rmk.add(r["SITE_NO"])
eff_date = next(iter(base.values()))["EFF_DATE"].replace("/", "-") if base else None

heliports = []
for sno, b in base.items():
    pr = pads.get(sno, [])
    p0 = pr[0] if pr else {}
    surf = clean(p0.get("SURFACE_TYPE_CODE"))
    lgt = clean(p0.get("RWY_LGT_CODE"))
    roof = (surf or "").replace("-", "") == "ROOFTOP" or sno in roof_rmk
    heliports.append({
        "id": b["ARPT_ID"], "n": b["ARPT_NAME"].strip(), "c": b["CITY"].strip(), "s": b["STATE_CODE"],
        "la": round(float(b["LAT_DECIMAL"]), 6), "lo": round(float(b["LONG_DECIMAL"]), 6),
        "el": float(b["ELEV"]) if b["ELEV"] else None,
        "u": b["FACILITY_USE_CODE"] or None, "ow": b["OWNERSHIP_TYPE_CODE"] or None,
        "pad": clean(p0.get("RWY_ID")),
        "sf": surf,
        "len": int(float(p0["RWY_LEN"])) if p0.get("RWY_LEN") else None,
        "wid": int(float(p0["RWY_WIDTH"])) if p0.get("RWY_WIDTH") else None,
        # lighting: NASR code; '' means not reported -> null (unknown), never assume unlit
        "lt": lgt,
        "rf": True if roof else None,
    })
hp_grid = collections.defaultdict(list)
for i, hp in enumerate(heliports): hp_grid[(math.floor(hp["la"]), math.floor(hp["lo"]))].append(i)

def match_heliport(lat, lon, name):
    ht = tokens(name); best, bd = None, 1e9
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            for i in hp_grid.get((math.floor(lat) + dy, math.floor(lon) + dx), []):
                hp = heliports[i]
                d = hav_m(lat, lon, hp["la"], hp["lo"])
                if d > 1500: continue
                share = len(ht & tokens(hp["n"])) > 0
                if (d <= 400 or share) and d < bd: best, bd = hp, d
    return best, bd

# ---------- 4. OSM ER entrances ----------
osm = json.load(open(os.path.join(RAW, "osm_er_entrances.json")))
osm_ts = (osm.get("osm3s") or {}).get("timestamp_osm_base", "")[:10]
# IMPORTANT: in OSM, entrance=emergency means an EMERGENCY EXIT (fire exit), NOT the ER entrance.
# Only emergency=emergency_ward_entrance is the ER entrance tag.
er_nodes = [e for e in osm["elements"] if e.get("tags", {}).get("emergency") == "emergency_ward_entrance"]
er_grid = collections.defaultdict(list)
for e in er_nodes: er_grid[(round(e["lat"], 1), round(e["lon"], 1))].append(e)
def match_er(lat, lon):
    best, bd = None, 1e9
    for dy in (-0.1, 0, 0.1):
        for dx in (-0.1, 0, 0.1):
            for e in er_grid.get((round(round(lat, 1) + dy, 1), round(round(lon, 1) + dx, 1)), []):
                d = hav_m(lat, lon, e["lat"], e["lon"])
                if d <= 350 and d < bd: best, bd = e, d
    return best

# ---------- Build hospitals ----------
EXCLUDE_TYPES = {"PSYCHIATRIC", "REHABILITATION", "LONG TERM CARE", "CHRONIC DISEASE"}
hosp, stats = [], collections.Counter()
for h in H:
    if h.get("STATUS") != "OPEN" or h.get("LATITUDE") is None: continue
    cms = match_cms(h)
    er = None
    if cms and cms.get("Emergency Services") in ("Yes", "No"):
        er = cms["Emergency Services"] == "Yes"
    gen, adult_explicit, peds, other = parse_trauma(h.get("TRAUMA"))
    has_level = gen is not None or peds is not None
    if er is False and not has_level: continue
    if er is None and not has_level and h.get("TYPE") in EXCLUDE_TYPES: continue
    lat, lon = float(h["LATITUDE"]), float(h["LONGITUDE"])
    hp, hpd = match_heliport(lat, lon, h["NAME"])
    erx = match_er(lat, lon)
    beds = h.get("BEDS"); beds = int(beds) if isinstance(beds, (int, float)) and beds > 0 else None
    rec = {
        "id": h["ID"], "n": h["NAME"].title() if h["NAME"].isupper() else h["NAME"],
        "a": clean(h.get("ADDRESS")), "c": clean(h.get("CITY")), "s": clean(h.get("STATE")), "z": clean(h.get("ZIP")),
        "la": round(lat, 6), "lo": round(lon, 6),
        "p": clean(h.get("TELEPHONE")), "w": clean(h.get("WEBSITE")),
        "b": beds, "o": clean(h.get("OWNER")), "t": clean(h.get("TYPE")),
        "tr": clean(h.get("TRAUMA")),           # raw text, shown verbatim on the profile
        "tl": gen, "tla": adult_explicit or None, "tp": peds, "tx": other,
        "er": er, "ccn": cms["Facility ID"] if cms else None,
        "cp": clean(cms.get("Telephone Number")) if cms else None,
        "co": clean(cms.get("Hospital Ownership")) if cms else None,
        "hp": {"Y": True, "N": False}.get(h.get("HELIPAD")),
        "faa": hp["id"] if hp else None, "faad": int(hpd) if hp else None,
        "ere": [round(erx["lat"], 6), round(erx["lon"], 6), erx["id"]] if erx else None,
        "src": clean(h.get("SOURCE")), "sd": ms_to_date(h.get("SOURCEDATE")),
    }
    hosp.append({k: v for k, v in rec.items() if v is not None})
    stats["total"] += 1
    stats["level_any"] += has_level
    stats["level_general"] += gen is not None
    stats["level_peds"] += peds is not None
    stats["level_I_II_general"] += gen in (1, 2)
    stats["other_designation_text_only"] += (other is not None and not has_level)
    stats["cms_matched"] += cms is not None
    stats["er_yes"] += er is True
    stats["er_unknown"] += er is None
    stats["hifld_helipad_flag_Y"] += h.get("HELIPAD") == "Y"
    stats["faa_heliport_matched"] += hp is not None
    stats["osm_er_entrance"] += erx is not None
    stats["beds"] += beds is not None
    stats["phone"] += rec["p"] is not None or rec["cp"] is not None
    stats["website"] += rec["w"] is not None
    stats["owner"] += rec["o"] is not None or rec["co"] is not None
    for lv in ("I", "II", "III", "IV", "V"):
        stats[f"general_level_{lv}"] += gen == ROMAN[lv]


# ---------- 5. Stroke center certification (CDC Atlas of Heart Disease and Stroke, 2022 layers) ----------
# CDC compiled these from The Joint Commission, DNV, HFAP/ACHC and state programs. Matching is
# conservative: a designation is attached only with name evidence in the same city/ZIP/address,
# and is DROPPED when two different hospitals match about equally well. Never inferred.
STROKE_LAYERS = {11: 1, 12: 2, 13: 3, 14: 4}   # 1 CSC, 2 Thrombectomy-capable / Primary Plus, 3 PSC, 4 ASRH
CERT = {"Joint": "TJC", "DNVGL": "DNV", "HFAP": "HFAP/ACHC", "State": "State"}
SPECIAL = re.compile(r"CHILD|MENTAL|BEHAVIOR|PSYCH|REHAB|KINDRED|SELECT SPECIALTY|LONG TERM|CANCER|ORTHOP|"
                     r"HEART HOSP|SURGICAL HOSP|WOMEN|TRANSPLANT|D/P|PAVILION")
ENTITY = re.compile(r"\b(SYSTEM|SYSTEMS|INC|LLC|L L C|LLLP|CORPORATION|CORP|AUTHORITY|DISTRICT|SERVICES|"
                    r"FOUNDATION|TRUSTEES|REGENTS|RECTOR|NETWORK|HEALTHCARE|HEALTH CARE)\b")
def ncity(c): return re.sub(r"[^A-Z]", "", (c or "").upper().replace("SAINT", "ST"))

def load_stroke():
    recs = []
    for layer, lvl in STROKE_LAYERS.items():
        f = os.path.join(RAW, "stroke", f"cdc_{layer}.json")
        if not os.path.exists(f): return None
        for ft in json.load(open(f))["features"]:
            a = ft["attributes"]; a["_lvl"] = lvl; recs.append(a)
    return recs

def match_stroke(recs, hosp):
    by_state = collections.defaultdict(list)
    for h in hosp: by_state[h.get("s")].append(h)
    best = {}   # hospital id -> stroke fields (highest level wins)
    st = collections.Counter()
    for r in recs:
        if r.get("LAT") is None: st["stroke_unmatched"] += 1; continue
        nm = (r.get("Site_Name") or "").upper()
        z = (r.get("PostalCode") or "").split("-")[0].strip().zfill(5)[:5]
        rt, ra, rn, rc = tokens(nm), norm_addr(r.get("Address")), street_no(r.get("Address")), ncity(r.get("City"))
        entity = bool(ENTITY.search(re.sub(r"[^A-Z ]", " ", nm)))
        cands = []
        for h in by_state.get((r.get("State") or "").strip().upper(), []):
            d = hav_m(r["LAT"], r["LONG"], h["la"], h["lo"])
            samez = (h.get("z") or "")[:5] == z
            samec = bool(rc) and rc == ncity(h.get("c"))
            if d > 5000 and not samez and not (samec and d <= 40000): continue
            if SPECIAL.search(h["n"].upper()) and not SPECIAL.search(nm): continue
            ht = tokens(h["n"]); j = len(rt & ht) / max(1, len(rt | ht))
            same_addr = bool(ra) and ra == norm_addr(h.get("a"))
            same_no = rn is not None and rn == street_no(h.get("a"))
            local = samec or samez
            if same_addr and (j > 0 or d <= 300): ok = True
            elif j >= 0.6: ok = d <= 5000 or local
            elif j >= 0.3: ok = local and d <= 1500 and not (entity and j < 0.5)
            elif same_no and j > 0: ok = local and d <= 1500
            else: ok = False
            if ok: cands.append((j + (0.5 if same_no else 0) + (1.0 if same_addr else 0) - d / 20000, h, same_addr, j))
        if not cands: st["stroke_unmatched"] += 1; continue
        cands.sort(key=lambda c: -c[0]); top = cands[0]; tt = tokens(top[1]["n"])
        dups = [c for c in cands[1:] if tokens(c[1]["n"]) == tt
                and hav_m(top[1]["la"], top[1]["lo"], c[1]["la"], c[1]["lo"]) <= 2000]   # same site listed twice
        if not top[2] and any(c not in dups and c[0] >= top[0] - 0.15 for c in cands[1:]):
            st["stroke_ambiguous_dropped"] += 1; continue
        st["stroke_records_matched"] += 1
        for c in [top] + dups:
            h = c[1]; cur = best.get(h["id"])
            if cur and cur["sk"] <= r["_lvl"]: continue
            rec = {"sk": r["_lvl"], "skc": CERT.get(r.get("Certifier"), clean(r.get("Certifier"))),
                   "sky": int(r["Year"]) if r.get("Year") else None,
                   "skp": clean(r.get("CertificationProgram")) if r["_lvl"] == 2 else None,
                   "skn": clean(r.get("Site_Name")) if c[3] < 1 else None}
            best[h["id"]] = {k: v for k, v in rec.items() if v is not None}
    return best, st

stroke_recs = load_stroke()
if stroke_recs is not None:
    stroke_by_id, sst = match_stroke(stroke_recs, hosp)
    for h in hosp:
        if h["id"] in stroke_by_id: h.update(stroke_by_id[h["id"]])
    stats.update(sst)
    stats["stroke_records"] = len(stroke_recs)
    stats["stroke_any"] = len(stroke_by_id)
    for lvl, key in ((1, "csc"), (2, "tsc"), (3, "psc"), (4, "asrh")):
        stats[f"stroke_{key}"] = sum(1 for v in stroke_by_id.values() if v["sk"] == lvl)

def cell_key(r): return (math.floor(r["la"]), math.floor(r["lo"]), r["la"], r["lo"])
hosp.sort(key=cell_key); heliports.sort(key=cell_key)

retrieved_stroke = open(os.path.join(RAW, "stroke", "retrieved_date.txt")).read().strip() if os.path.exists(os.path.join(RAW, "stroke", "retrieved_date.txt")) else None
retrieved = open(os.path.join(RAW, "retrieved_date.txt")).read().strip() if os.path.exists(os.path.join(RAW, "retrieved_date.txt")) else time.strftime("%Y-%m-%d")
meta = {
  "built": time.strftime("%Y-%m-%d"),
  "retrieved": retrieved,
  "sources": {
    "hifld": {"name": "HIFLD Open Hospitals (archived; HIFLD Open was deactivated 2025-08-26)",
              "mirror": hifld["source"], "archive": "https://doi.org/10.3886/E239108V1",
              "dataAsOf": hifld_src_date, "license": "Public domain / 'None (Public Use)' per HIFLD metadata"},
    "cms": {"name": "CMS Provider Data Catalog: Hospital General Information (xubh-q36u)",
            "url": "https://data.cms.gov/provider-data/dataset/xubh-q36u",
            "modified": cms_meta.get("modified"), "license": "U.S. Government work, public"},
    "faa": {"name": "FAA NASR 28-day subscription, APT CSV (5010 data)", "cycle": cycle, "effective": eff_date,
            "url": "https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/",
            "license": "U.S. Government work, public domain"},
    "osm": {"name": "OpenStreetMap via Overpass API (emergency=emergency_ward_entrance)", "snapshot": osm_ts,
            "license": "ODbL 1.0, (c) OpenStreetMap contributors"},
    **({"stroke": {"name": "CDC Atlas of Heart Disease and Stroke: stroke centers by certification (TJC, DNV, HFAP/ACHC, state)",
                   "url": "https://onemap.cdc.gov/onemapservices/rest/services/NCCDPHP/CDC_hospitals/MapServer",
                   "dataAsOf": "2022", "snapshot": retrieved_stroke,
                   "license": "U.S. Government work (CDC), public"}} if stroke_recs is not None else {}),
  },
  "coverage": dict(stats),
  "heliports_total": len(heliports),
  "heliports_rooftop": sum(1 for x in heliports if x.get("rf")),
  "heliports_lighting_reported": sum(1 for x in heliports if x.get("lt")),
  "heliports_surface_reported": sum(1 for x in heliports if x.get("sf")),
}
# No build date inside the row files: their sha256 changes only when the data does.
json.dump({"v": 1, "rows": hosp}, open(os.path.join(OUT, "hospitals.json"), "w"), separators=(",", ":"))
json.dump({"v": 1, "rows": heliports}, open(os.path.join(OUT, "heliports.json"), "w"), separators=(",", ":"))
json.dump(meta, open(os.path.join(OUT, "dataset_meta.json"), "w"), indent=1)
print(json.dumps(meta, indent=1))
for f in ("hospitals.json", "heliports.json"):
    print(f, os.path.getsize(os.path.join(OUT, f)) // 1024, "KB")

# Build 41: trauma levels are re-derived from current state lists + ACS (tools/trauma/README.md). Never shows a
# level no current source confirms. Uses the committed raw lists in tools/trauma/raw (refresh with
# tools/trauma/fetch_trauma_sources.sh).
import subprocess
subprocess.run([sys.executable, os.path.join(HERE, "trauma", "apply_trauma.py"), "--data", OUT,
                "--hifld", os.path.join(HERE, "raw", "hifld_hospitals.json")], check=True)
