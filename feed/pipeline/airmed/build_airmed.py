#!/usr/bin/env python3
"""
Build airmed.json (bundled resource + data-feed file) from the verified directory CSV.

usage: build_airmed.py <csv> <gazetteer dir> <out airmed.json>

Inputs
  tools/airmed/us-air-ambulance-dispatch.csv  every number was re-read on the operator's own page
                                               on the verified date in the file (no guesses).
  US Census Bureau 2024 Gazetteer files (public domain), put in <gazetteer dir>:
    https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_Gaz_place_national.zip
    https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_Gaz_counties_national.zip

Output rows = one per (program, phone). CSV rows that repeat the same program and number for
several states are merged (states, base cities and source URLs are unioned).

Base locations are the Census internal point of the named city / county. They are NOT helipad
coordinates. A base city that can't be matched is listed in "unresolved"; a program with no matched
base at all gets one base per served state at the state centroid (area-weighted county centroids),
flagged approx=true.
"""
import csv, json, re, sys, os, time, hashlib

csv_path, gaz_dir, out_path = sys.argv[1:4]

def norm(s):
    s = s.lower().replace("’", "'").replace("’", "'")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\bsaint\b", "st", s)
    s = re.sub(r"\bfort\b", "ft", s)
    s = re.sub(r"\bmount\b", "mt", s)
    return re.sub(r"\s+", " ", s).strip()

SUFFIX = re.compile(r"\s+(city and borough|urban county|consolidated government|metropolitan government|unified government|"
                    r"charter township|zona urbana|city|town|village|cdp|borough|municipality|comunidad|plantation|"
                    r"township|county|parish)(\s+\(balance\))?$", re.I)

def rd(name):
    return csv.DictReader(open(os.path.join(gaz_dir, name), encoding="utf-8"), delimiter="\t")

def clean_keys(row):
    return {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items()}

places = {}      # (state, normname) -> [(rank, aland, lat, lon, fullname)]
for r in map(clean_keys, rd("2024_Gaz_place_national.txt")):
    base = SUFFIX.sub("", r["NAME"]).strip()
    rank = 0 if r["FUNCSTAT"] == "A" else 1
    places.setdefault((r["USPS"], norm(base)), []).append((rank, -float(r["ALAND_SQMI"] or 0), float(r["INTPTLAT"]), float(r["INTPTLONG"]), r["NAME"]))
subs = {}        # New England towns, NY/PA/MI/WI townships etc.: (state, normname) -> (aland, lat, lon, name)
for r in map(clean_keys, rd("2024_Gaz_cousubs_national.txt")):
    base = SUFFIX.sub("", r["NAME"]).strip()
    subs.setdefault((r["USPS"], norm(base)), []).append((-float(r["ALAND_SQMI"] or 0), float(r["INTPTLAT"]), float(r["INTPTLONG"]), r["NAME"]))
counties = {}    # (state, normname) -> (lat, lon, name)
cw = {}          # state -> [(weight, lat, lon)]
for r in map(clean_keys, rd("2024_Gaz_counties_national.txt")):
    base = re.sub(r"\s+(county|parish|borough|census area|municipio|municipality|city and borough)$", "", r["NAME"], flags=re.I)
    la, lo = float(r["INTPTLAT"]), float(r["INTPTLONG"])
    counties[(r["USPS"], norm(base))] = (la, lo, r["NAME"])
    cw.setdefault(r["USPS"], []).append((max(float(r["ALAND_SQMI"] or 0), 1.0), la, lo))
centroid = {}
for st, v in cw.items():
    w = sum(x[0] for x in v)
    centroid[st] = (sum(x[0] * x[1] for x in v) / w, sum(x[0] * x[2] for x in v) / w)
STATES = {s for s, _ in places}
STATE_NAMES = {}  # not needed for matching

def lookup(name, states):
    """-> (lat, lon, source, matched) or None"""
    n = norm(name)
    if not n: return None
    for st in states:
        c = sorted(places.get((st, n), []))
        if c:
            return c[0][2], c[0][3], "census-place", f"{c[0][4]}, {st}"
    for st in states:
        c = sorted(subs.get((st, n), []))
        if c:
            return c[0][1], c[0][2], "census-cousub", f"{c[0][3]}, {st}"
    return None

def lookup_county(name, states):
    n = norm(re.sub(r"\s+(county|co)\.?$", "", name, flags=re.I))
    for st in states:
        c = counties.get((st, n))
        if c: return c[0], c[1], "census-county", f"{c[2]}, {st}"
    return None

# Spelling / naming differences between operator pages and Census names (checked by hand).
ALIAS = {"dequeen": "De Queen", "middlesboro": "Middlesborough", "mcclellan": "McClellan Park",
         "dutch harbor": "Unalaska", "moloka i": "Kaunakakai", "garden city ks": "Garden City",
         "valley children s hospital madera": "Madera", "children s englewood": "Englewood",
         "the shoals": "Muscle Shoals", "fort defiance": "Fort Defiance"}

def parse_bases(text, row_states):
    """Split the 'base cities (as listed)' cell into candidate (name, [states]) pairs."""
    out = []
    if not text.strip(): return out
    parts = [p.strip() for p in text.split(";")]
    if len(parts) == 1 and "," in text and "(" not in text:
        toks = [t.strip() for t in text.split(",")]
        merged = []
        for t in toks:
            if re.fullmatch(r"[A-Z]{2}", t) and merged: merged[-1] += " " + t
            else: merged.append(t)
        parts = merged
    for p in parts:
        p = re.sub(r"^\s*and\s+", "", p)
        if not p: continue
        st = [s for s in re.findall(r"\(([A-Z]{2})\)", p) if s in STATES]
        p0 = re.sub(r"\([^)]*\)", " ", p)            # drop parentheticals
        m = re.search(r"[–-]\s*\d+\s*[–-]?\s*(.*)$", p0)  # "Air Evac Lifeteam 59 – Keokuk, IA" / "…Lifeteam –127 Crockett"
        if m and re.search(r"lifeteam", p0, re.I): p0 = m.group(1)
        p0 = re.sub(r"(?i)^air evac lifeteam\s*\d*\s*[–-]?\s*", "", p0)
        m = re.search(r"[, ]\s*([A-Z]{2})\s*$", p0.strip())
        if m and m.group(1) in STATES:
            st = [m.group(1)] + st; p0 = p0.strip()[:m.start()]
        p0 = p0.split(" / ")[0]
        p0 = ALIAS.get(norm(p0), p0)
        p0 = re.sub(r"(?i)\b(area|region|statewide|base sites?)\b", "", p0).strip(" ,/")
        p0 = re.sub(r"(?i)\bfurther\b.*$", "", p0).strip()
        out.append((p.strip(), p0, st or list(row_states)))
    return out

PEDS = re.compile(r"children|kangaroo|teddy bear|just for kids|perinatal|angel one|airbear|\(hal\)|ecic", re.I)
AGENCY = re.compile(r"hospital and ems|ems and hospital|healthcare professionals|first responder|hospitals/agencies|ems responder|"
                    r"hospital/physician|inter-?facility|public safety agency|referring", re.I)

def e164(tel, display):
    m = re.fullmatch(r"tel:\+1(\d{10})", tel.strip())
    d = re.sub(r"\D", "", display)
    assert m and m.group(1) == d[-10:] and len(d) in (10, 11), (tel, display)
    return "+1" + m.group(1)

rows = list(csv.DictReader(open(csv_path, encoding="utf-8")))
groups = {}
for r in rows:
    prog = r["program name"].strip()
    ph = e164(r["tel link"], r["dispatch / request-a-flight phone"])
    key = (prog.lower(), ph)
    g = groups.setdefault(key, dict(program=prog, operator=r["operator/parent"].strip(), phone=ph,
                                    display=r["dispatch / request-a-flight phone"].strip(), types=[], classes=set(),
                                    notes=[], states=[], bases=[], urls=[], verified=set()))
    for s in [x.strip() for x in r["state(s) served"].split(",")]:
        if s and s not in g["states"]: g["states"].append(s)
    t = r["number type as labeled on page"].strip()
    if t and t not in g["types"]: g["types"].append(t)
    g["classes"].add(r["number class"].strip())
    n = r["who may request / notes"].strip()
    if n and n not in g["notes"]: g["notes"].append(n)
    u = r["source URL"].strip()
    if u and u not in g["urls"]: g["urls"].append(u)
    vd = re.match(r"\d{4}-\d{2}-\d{2}", r["verified (date)"])
    g["verified"].add(vd.group(0))
    g["bases"].append((r["base cities (as listed)"], [x.strip() for x in r["state(s) served"].split(",")]))

out_rows, stats = [], dict(resolved=0, unresolved=0, centroid_programs=0)
unres_log = []
used_ids = set()
for key, g in sorted(groups.items(), key=lambda kv: (kv[1]["states"][0], kv[1]["program"].lower(), kv[1]["phone"])):
    bases, unresolved, seen = [], [], set()
    for text, rs in g["bases"]:
        for raw, name, sts in parse_bases(text, rs):
            hit = lookup(name, sts) or lookup_county(name, sts) if name else None
            if not hit and name and re.search(r"(?i)\bco\.?$|county", name): hit = lookup_county(name, sts)
            if hit:
                la, lo, src, matched = hit
                k = (round(la, 3), round(lo, 3))
                if k in seen: continue
                seen.add(k)
                bases.append(dict(name=matched, lat=round(la, 5), lon=round(lo, 5), approx=(src == "census-county"), src=src))
                stats["resolved"] += 1
            else:
                if raw not in unresolved: unresolved.append(raw)
                stats["unresolved"] += 1
                unres_log.append((g["program"], raw))
    approx_only = False
    if not bases:
        approx_only = True
        stats["centroid_programs"] += 1
        for s in g["states"]:
            if s in centroid:
                bases.append(dict(name=f"{s} (state centroid, approximate)", lat=round(centroid[s][0], 5),
                                  lon=round(centroid[s][1], 5), approx=True, src="state-centroid"))
    slug = re.sub(r"[^a-z0-9]+", "-", g["program"].lower()).strip("-")[:48]
    pid = f"{slug}-{g['phone'][-10:]}"
    assert pid not in used_ids, pid
    used_ids.add(pid)
    blob = " | ".join(g["notes"] + g["types"])
    agency = bool(AGENCY.search(blob))
    note = "; ".join(n for n in g["notes"] if n)
    out_rows.append(dict(
        id=pid, program=g["program"], operator=g["operator"], states=g["states"], phone=g["phone"], phoneDisplay=g["display"],
        numberType="; ".join(g["types"])[:200], numberClass=sorted(g["classes"])[0],
        agencyOnly=agency, requestNote=note[:240], specialty=bool(PEDS.search(g["program"])),
        bases=bases, baseApprox=approx_only, unresolved=unresolved,
        sourceURL=g["urls"][0], sourceURLs=g["urls"], verified=max(g["verified"])))

dates = sorted({r["verified"] for r in out_rows})
doc = dict(v=1, dataDate=dates[-1], generated=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           count=len(out_rows),
           notice="Numbers are copied from each operator's own public web page on the verified date. This is not a dispatch or availability service. Call 911 first.",
           geocoding="US Census Bureau 2024 Gazetteer (places, counties). A base location is the named city or county's internal point, not a helipad.",
           rows=out_rows)
# One program per line: small, and a feed update diffs line by line.
head = {k: v for k, v in doc.items() if k != "rows"}
with open(out_path, "w", encoding="utf-8") as f:
    f.write(json.dumps(head, ensure_ascii=False)[:-1] + ',\n"rows": [\n')
    f.write(",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in out_rows))
    f.write("\n]}\n")
print(f"{len(out_rows)} programs from {len(rows)} CSV rows; {len({r['phone'] for r in out_rows})} distinct numbers; "
      f"bases resolved {stats['resolved']}, unresolved {stats['unresolved']}, programs on state centroid only {stats['centroid_programs']}; dataDate {dates}")
open(out_path + ".unresolved.txt", "w").write("\n".join(f"{p}\t{r}" for p, r in unres_log))
