#!/usr/bin/env python3
"""Audit and set trauma levels in hospitals.json from CURRENT official sources (build 41+).

    python3 tools/trauma/apply_trauma.py [--data EPMedRoute/Resources/Data] [--hifld tools/raw/hifld_hospitals.json]

Precedence (documented in tools/trauma/README.md):
  1. The state's official designation list (legal basis), where we have one for that state.
  2. ACS verification (national), for states with no list here, for pediatric levels the state list
     doesn't give, and for an ACS-verified hospital that is missing from its state list (flagged).
  3. Otherwise the level is BLANK (unknown). The 2024 HIFLD trauma text stays in "tr" (not shown)
     and "tu": true marks "HIFLD listed a level that no current source confirms".
A level is written only when a source record is matched to the hospital confidently and uniquely.
Idempotent: it always recomputes from "tr" (HIFLD, never modified) + the cached sources.
"""
import argparse, collections, datetime, json, math, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sources as S

ap = argparse.ArgumentParser()
ap.add_argument("--data", default=os.path.join(HERE, "..", "..", "EPMedRoute", "Resources", "Data"))
ap.add_argument("--hifld", default=os.path.join(HERE, "..", "raw", "hifld_hospitals.json"))
ap.add_argument("--report", default=os.path.join(HERE, "report"))
ap.add_argument("--today", default=datetime.date.today().isoformat())
args = ap.parse_args()
os.makedirs(args.report, exist_ok=True)

ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V"}
RET = json.load(open(os.path.join(HERE, "raw", "retrieved.json")))

def hav_m(a, b, c, d):
    p = math.pi / 180
    x = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742000 * math.asin(math.sqrt(min(1, x)))

# ---------- names ----------
SYN = {"CTR": "CENTER", "CNTR": "CENTER", "MED": "MEDICAL", "HOSP": "HOSPITAL", "REGL": "REGIONAL", "RGNL": "REGIONAL",
       "REG": "REGIONAL", "MEML": "MEMORIAL", "MEM": "MEMORIAL", "UNIV": "UNIVERSITY", "HLTH": "HEALTH", "MT": "MOUNT",
       "FT": "FORT", "CHILDRENS": "CHILDREN", "CHILD": "CHILDREN", "HOSPITALS": "HOSPITAL", "CTRS": "CENTER",
       "SAINTS": "SAINT", "STS": "SAINT", "PEDIATRIC": "CHILDREN"}
PHRASES = [(r"UNIVERSITY OF TEXAS MEDICAL BRANCH", "UTMB"), (r"BAYLOR SCOTT (AND )?WHITE", "BSW"),
           (r"UNIVERSITY OF CALIFORNIA,? ", "UC "), (r"\bU OF ", "UNIVERSITY OF "), (r"\bUW MEDICINE\b", "UW")]
STOP = set("THE OF AND AT A AN IN INC LLC LP DBA HOSPITAL MEDICAL CENTER HEALTH HEALTHCARE SYSTEM SYSTEMS CAMPUS "
           "SERVICES CARE CLINIC CLINICS NETWORK MEDICINE".split())
GENERIC = set("REGIONAL MEMORIAL COMMUNITY GENERAL COUNTY UNIVERSITY SAINT CHILDREN".split())
# Health-system brand words: the same hospital is often printed with and without them, so they are
# ignored when comparing names (never used as evidence on their own).
BRAND = set("UW UNITYPOINT MERCYONE COREWELL HENRY FORD TRINITY MYMICHIGAN HCA FLORIDA ASCENSION ADVENTHEALTH CHRISTUS "
            "BSW BAYLOR TEXAS HERMANN MULTICARE PROVIDENCE PEACEHEALTH DIGNITY SUTTER KAISER PERMANENTE FOUNDATION "
            "ATRIUM NOVANT PRISMA OCHSNER WELLSTAR PIEDMONT ESSENTIA SANFORD AVERA AURORA ADVOCATE BANNER HONORHEALTH "
            "INTERMOUNTAIN UCHEALTH MCLAREN ASPIRUS MUNSON BRONSON SPARROW CHI SSM OSF BJC UPMC NYU LANGONE NORTHWELL "
            "HACKENSACK MERIDIAN UTMB UTHEALTH CONFLUENCE MEMORIALCARE SCRIPPS SHARP STEWARD LIFEPOINT PRIME "
            "INSIGHT BEACON ASPIRE DMC WMCHEALTH ALLINA FAIRVIEW HEALTHPARTNERS MAYO MARSHFIELD GUNDERSEN "
            "THEDACARE FROEDTERT".split())
def toks(s):
    s = " ".join((s or "").upper().replace("’", "'").replace("&", " AND ").split())
    for p, r in PHRASES: s = re.sub(p, r, s)
    s = re.sub(r"\bST\.?\s", "SAINT ", s)
    s = re.sub(r"'S\b", "S", s)
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    out = [SYN.get(t, t) for t in s.split()]
    return [t for t in out if len(t) > 1 or t.isdigit()]
def core(s, drop=()):
    """Distinctive name tokens: no stop / generic / brand words, no city or state words."""
    return {t for t in toks(s) if t not in STOP and t not in GENERIC and t not in BRAND and t not in drop}
def full(s):
    return {t for t in toks(s) if t not in STOP}
DF = collections.Counter()      # token -> number of hospitals in the bundle using it (per state), filled below
def distinctive(t, st): return DF[(st, t)] <= 3
def sim(a, b, st, drop=()):
    """None when either name has no distinctive words left (e.g. 'Corewell Health Ludington Hospital')."""
    ca, cb = core(a, drop), core(b, drop)
    if not ca or not cb:
        # one name is only brand / generic / place words: compare the whole names instead
        fa, fb = full(a), full(b)
        if not fa or not fb:
            fa, fb = set(toks(a)), set(toks(b))      # e.g. "Medical Center Hospital" (Odessa)
            if not fa or not fb: return None
            return round(0.9 * len(fa & fb) / len(fa | fb), 3)
        return round(0.95 * len(fa & fb) / len(fa | fb), 3)
    inter = ca & cb
    if not inter: return 0.0
    jac = len(inter) / len(ca | cb)
    small = min(len(ca), len(cb))
    cont = len(inter) / small
    if small == 1 and not any(distinctive(t, st) for t in inter): cont = jac
    fa, fb = full(a), full(b)
    fj = len(fa & fb) / max(1, len(fa | fb))
    return max(jac, 0.85 * cont, fj)
def ncity(c):
    c = (c or "").upper().replace("SAINT", "ST").replace("MOUNT ", "MT ").replace("FORT ", "FT ")
    c = re.sub(r"\b(TWP|TOWNSHIP)\b", "", c)
    return re.sub(r"[^A-Z]", "", c)
def street_no(a):
    m = re.match(r"\s*(\d+)", a or ""); return m.group(1) if m else None
def street_words(a):
    return {t for t in re.sub(r"[^A-Z ]", " ", (a or "").upper()).split() if len(t) > 2 and t not in
            ("STREET", "AVENUE", "ROAD", "DRIVE", "BLVD", "BOULEVARD", "HIGHWAY", "NORTH", "SOUTH", "EAST", "WEST", "SUITE")}
SPECIAL = re.compile(r"HEART HOSP|HEART INSTITUTE|HEART CENTER|SURGICAL|SURGERY|REHAB|PSYCH|BEHAVIOR|MENTAL|WOMEN|WOMAN|"
                     r"CANCER|ORTHOP|KINDRED|SPECIALTY|REGENCY|LONG TERM|LTAC|SPECIALTY HOSP|TRANSPLANT|D/P|\bEYE\b|SPINE|"
                     r"VIBRA|ENCOMPASS|LIFECARE|CORNERSTONE|POST ACUTE|CONTINUECARE|NOBLE|EMERGENCY CENTER|EMERGENCY ROOM|"
                     r"\bER\b|FREESTANDING|EMERGICARE|VETERANS|\bVA\b")
CHILD_WORD = re.compile(r"CHILDREN|CHILDRENS|CHILD'S|PEDIATRIC")
def row_is_child(h):
    """Children's hospital by NAME (HIFLD type CHILDREN alone is not trusted: e.g. Childress Regional is typed CHILDREN)."""
    n = (h.get("n") or "").upper().replace("’", "'")
    return bool(CHILD_WORD.search(n)) or (h.get("t") == "CHILDREN" and "ARNOLD PALMER" in n)
ACUTE = {"GENERAL ACUTE CARE", "CRITICAL ACCESS", "MILITARY", "CHILDREN", "WOMEN", None}

# ---------- data ----------
hpath = os.path.join(args.data, "hospitals.json")
doc = json.load(open(hpath)); H = doc["rows"]
county = {}
hifld_rows = []
SUBSET = os.path.join(HERE, "raw", "hifld_hospitals_subset.json.gz")   # committed copy of the columns used here
if os.path.exists(args.hifld):
    hifld_rows = json.load(open(args.hifld))["rows"]
elif os.path.exists(SUBSET):
    import gzip
    hifld_rows = json.load(gzip.open(SUBSET, "rt"))["rows"]
county = {r["ID"]: (r.get("COUNTY") or "").upper() for r in hifld_rows}   # both inputs (full file or committed subset)
ROMAN_R = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5}

def parse_hifld(raw):
    """Same rule as build_dataset.parse_trauma: the level shown in build 40 and earlier."""
    if not raw: return None, None
    gen = peds = None
    for seg in re.split(r"[,/]", raw.upper()):
        m = re.search(r"LEVEL\s+(IV|V|I{1,3})\b", seg)
        if "REHAB" in seg or not m: continue
        v = ROMAN_R[m.group(1)]
        if "PEDIATRIC" in seg: peds = v if peds is None else min(peds, v)
        else: gen = v if gen is None else min(gen, v)
    return gen, peds

TYPE_FIXES = {f["id"]: f for f in json.load(open(os.path.join(HERE, "aliases.json"))).get("type_fixes", [])}
for h in H:
    if h["id"] in TYPE_FIXES and h.get("t") == TYPE_FIXES[h["id"]]["from"]: h["t"] = TYPE_FIXES[h["id"]]["to"]
by_state = collections.defaultdict(list)
for h in H: by_state[h.get("s")].append(h)
for h in H:
    for t in set(toks(h["n"])): DF[(h.get("s"), t)] += 1
ALIASES = json.load(open(os.path.join(HERE, "aliases.json")))["aliases"]
ALIAS = {(a["source"], a["source_name"].upper()): a["id"] for a in ALIASES}

def candidates(rec, rows, allow_city_unique=True):
    out = []
    st = rec["state"]
    rc, rz, rn = ncity(rec.get("city")), (rec.get("zip") or "")[:5], street_no(rec.get("addr"))
    rw = street_words(rec.get("addr"))
    rcounty = (rec.get("county") or "").upper().replace(" COUNTY", "").strip()
    src_child = bool(CHILD_WORD.search(rec["name"].upper().replace("’", "'")))
    combined = src_child and bool(re.search(r"/| & | AND ", rec["name"].upper()))
    src_special = bool(SPECIAL.search(rec["name"].upper()))
    city_rows = [h for h in rows if rc and ncity(h.get("c")) == rc and h.get("t") in ACUTE
                 and not SPECIAL.search(h["n"].upper()) and not row_is_child(h)]
    for h in rows:
        d = hav_m(rec["lat"], rec["lon"], h["la"], h["lo"]) if rec.get("lat") is not None else None
        samec = bool(rc) and rc == ncity(h.get("c"))
        samez = bool(rz) and rz == (h.get("z") or "")[:5]
        samecty = bool(rcounty) and rcounty == county.get(h["id"], "").replace(" COUNTY", "").strip()
        hc = row_is_child(h)
        if hc and not src_child: continue
        if src_child and not hc and not combined: continue
        drop = set(toks(rec.get("city"))) | set(toks(h.get("c"))) | set(toks(rec.get("county"))) | {st}
        s = sim(rec["name"], h["n"], st, drop)
        if SPECIAL.search(h["n"].upper()) and not src_special and not (d is not None and d <= 300 and (s or 0) >= 0.5): continue
        same_no = rn is not None and rn == street_no(h.get("a"))
        same_street = same_no and bool(rw & street_words(h.get("a")))
        sv = s or 0
        why = None
        if d is not None and d <= 300 and (sv > 0 or same_no): why = "coords<=300m+name"
        elif sv >= 0.5 and (samec or samez or samecty or (d is not None and d <= 15000)): why = "name+place"
        elif sv >= 0.34 and (samez or (d is not None and d <= 2000)): why = "name+zip/near"
        elif same_street and (samez or samec): why = "street address"
        elif sv >= 0.8 and d is None and not rc and not rz and not rcounty: why = "strong name, statewide"
        elif allow_city_unique and not core(rec["name"], drop) and samec and len(city_rows) == 1 and h is city_rows[0] \
                and not src_child: why = "only hospital in city"
        if not why: continue
        exact = " ".join(toks(rec["name"])) == " ".join(toks(h["n"]))
        score = sv + (0.4 if exact else 0) + (0.3 if samez else 0) + (0.1 if samec else 0) + (0.3 if same_no else 0) + (0.2 if same_street else 0)
        if d is not None: score += 0.4 if d <= 300 else 0.2 if d <= 1500 else 0
        out.append((round(score, 3), h, sv, d, why))
    out.sort(key=lambda c: -c[0])
    return out

NON_ACUTE = {"PSYCHIATRIC", "REHABILITATION", "LONG TERM CARE", "CHRONIC DISEASE"}

def resolve(rec, rows, allow_city_unique=True):
    """-> (list of matched rows, status, detail). Same-site duplicate rows all get the match."""
    aid = ALIAS.get((rec["src"], rec["name"].upper()))
    if aid == "ADD": return [], "unmatched", {"why": "alias: add from ACS"}
    if aid:
        hit = [h for h in rows if h["id"] == aid]
        if hit: return hit, "matched", {"score": 9, "sim": None, "d_m": None, "why": "manual alias (aliases.json)"}
    c = candidates(rec, rows, allow_city_unique)
    if not c: return [], "unmatched", None
    top = c[0]; tt = core(top[1]["n"])
    def same_site(x):
        d = hav_m(top[1]["la"], top[1]["lo"], x[1]["la"], x[1]["lo"])
        if d > 500: return False
        # never spread a level to a different kind of building on the campus (heart, transplant, LTAC, women's, children's)
        if SPECIAL.search(x[1]["n"].upper()) and not SPECIAL.search(top[1]["n"].upper()): return False
        if row_is_child(x[1]) != row_is_child(top[1]): return False
        n1 = re.match(r"\s*(\d+)", top[1].get("a") or ""); n2 = re.match(r"\s*(\d+)", x[1].get("a") or "")
        if n1 and n2 and n1.group(1) == n2.group(1) and (sim(top[1]["n"], x[1]["n"], rec["state"]) or 0) >= 0.3: return True
        return (sim(top[1]["n"], x[1]["n"], rec["state"]) or 0) >= 0.6 and (core(x[1]["n"]) == tt or d <= 250)
    dup = [x for x in c[1:] if same_site(x)]
    rivals = [x for x in c[1:] if x not in dup and x[0] > top[0] - 0.1
              and not (SPECIAL.search(x[1]["n"].upper()) and not SPECIAL.search(top[1]["n"].upper()))
              and not (x[1].get("t") in NON_ACUTE and top[1].get("t") not in NON_ACUTE)]
    if rivals:
        return [], "ambiguous", [(round(x[0], 2), x[1]["id"], x[1]["n"], x[1].get("c")) for x in [top] + rivals]
    site = [top[1]] + [x[1] for x in dup]
    # A psychiatric / long-term-care row on the same campus as an acute row is a licensing duplicate: the level goes
    # on the acute row only. (Where HIFLD typed the only row "LONG TERM CARE", e.g. many Kansas hospitals, it stays.)
    if any(h.get("t") not in NON_ACUTE for h in site): site = [h for h in site if h.get("t") not in NON_ACUTE]
    return site, "matched", {"score": top[0], "sim": round(top[2], 2), "d_m": None if top[3] is None else int(top[3]), "why": top[4]}

def put(rid, src, rec, sc):
    """Record the best list entry per (row, source). A state list may name one hospital twice, once for the adult
    level and once for its pediatric service (e.g. "Hennepin Healthcare" + "Hennepin Healthcare Children's Hospital"):
    an adult-only and a peds-only entry on the same row are combined instead of one replacing the other."""
    prev = match[rid].get(src)
    if prev is not None:
        a, b = prev[0], rec
        if (a["adult"] is None) != (b["adult"] is None) and (a["peds"] is None) != (b["peds"] is None) \
                and (a["adult"] is None) == (a["peds"] is not None) and (b["adult"] is None) == (b["peds"] is not None):
            ad, pd = (a, b) if a["adult"] is not None else (b, a)
            match[rid][src] = (dict(ad, peds=pd["peds"], peds_entry=pd["name"]), max(prev[1], sc)); return
        if sc <= prev[1]: return
    match[rid][src] = (rec, sc)

# ---------- run sources ----------
recs = S.load_all()
state_lists = {k: v for k, v in S.SOURCES.items() if v["kind"] == "state"}
covered = {v["state"]: k for k, v in state_lists.items()}
match = collections.defaultdict(dict)     # row id -> {src: (rec, score)}
log = collections.defaultdict(list)       # src -> [(status, rec, detail, ids)]
for src, rl in recs.items():
    for rec in rl:
        if src != "acs" and rec["state"] != S.SOURCES[src]["state"]:
            log[src].append(("out_of_state", rec, None, [])); continue
        rows, st, det = resolve(rec, by_state.get(rec["state"], []))
        log[src].append((st, rec, det, [r["id"] for r in rows]))
        for r in rows: put(r["id"], src, rec, det["score"])

# ---------- additions: state-list / ACS facilities not in the bundle but present (OPEN) in HIFLD ----------
added = []
have = {h["id"] for h in H}
hifld_by_state = collections.defaultdict(list)
for r in hifld_rows:
    if r.get("STATUS") == "OPEN" and r.get("LATITUDE") is not None and r["ID"] not in have:
        hifld_by_state[r.get("STATE")].append({"id": r["ID"], "n": r["NAME"].title() if r["NAME"].isupper() else r["NAME"],
            "a": r.get("ADDRESS"), "c": r.get("CITY"), "s": r.get("STATE"), "z": r.get("ZIP"), "la": round(float(r["LATITUDE"]), 6),
            "lo": round(float(r["LONGITUDE"]), 6), "t": r.get("TYPE"), "_raw": r})
for src, entries in log.items():
    for i, (st, rec, det, ids) in enumerate(entries):
        if st != "unmatched": continue
        rows, st2, det2 = resolve(rec, hifld_by_state.get(rec["state"], []), allow_city_unique=False)
        if st2 != "matched" or len(rows) != 1 or (det2["sim"] or 0) < 0.5: continue
        h = rows[0]
        if h["t"] in ("PSYCHIATRIC", "REHABILITATION", "LONG TERM CARE", "CHRONIC DISEASE"): continue
        if h["id"] not in have:
            r = h["_raw"]
            new = {k: v for k, v in h.items() if not k.startswith("_") and v not in (None, "", "NOT AVAILABLE")}
            new.update({k: v for k, v in {"p": r.get("TELEPHONE") if r.get("TELEPHONE") not in (None, "NOT AVAILABLE") else None,
                        "w": r.get("WEBSITE") if r.get("WEBSITE") not in (None, "NOT AVAILABLE") else None,
                        "b": int(r["BEDS"]) if isinstance(r.get("BEDS"), (int, float)) and r["BEDS"] > 0 else None,
                        "o": r.get("OWNER") if r.get("OWNER") not in (None, "NOT AVAILABLE") else None,
                        "tr": r.get("TRAUMA") if r.get("TRAUMA") not in (None, "NOT AVAILABLE") else None,
                        "hp": {"Y": True, "N": False}.get(r.get("HELIPAD")), "src": r.get("SOURCE"),
                        "sd": datetime.datetime.fromtimestamp(r["SOURCEDATE"] / 1000, datetime.timezone.utc).strftime("%Y-%m-%d") if r.get("SOURCEDATE") else None,
                        "add": "b41"}.items() if v is not None})
            H.append(new); have.add(new["id"]); by_state[new["s"]].append(new); added.append(new)
        entries[i] = ("matched_added", rec, det2, [h["id"]])
        put(h["id"], src, rec, det2["score"])

# ACS facilities with no bundle row and no HIFLD row (new hospitals, e.g. opened after 2024): add from ACS's own
# address and coordinates, only when no bundled hospital within 1.5 km shares a distinctive name word.
for i, (st, rec, det, ids) in enumerate(log["acs"]):
    if st not in ("unmatched", "ambiguous") or rec.get("lat") is None or not rec["state"] or rec.get("part") == "child": continue
    forced = ALIAS.get(("acs", rec["name"].upper())) == "ADD"
    near = [h for h in by_state.get(rec["state"], []) if hav_m(rec["lat"], rec["lon"], h["la"], h["lo"]) <= 1500
            and (core(h["n"]) & core(rec["name"]) or st == "ambiguous")]
    if near and not forced: continue
    if st == "ambiguous" and any(hav_m(rec["lat"], rec["lon"], h["la"], h["lo"]) <= 1500 for h in by_state.get(rec["state"], [])) and not forced: continue
    nid = f"acs{rec['acs_id']}"
    if nid not in have:
        new = {"id": nid, "n": rec["name"].replace(", Inc", ""), "a": (rec.get("addr") or "").upper() or None,
               "c": (rec.get("city") or "").upper() or None, "s": rec["state"], "z": rec.get("zip"),
               "la": round(rec["lat"], 6), "lo": round(rec["lon"], 6), "t": "CHILDREN" if S.is_childrens(rec["name"]) or (rec.get("peds") and not rec.get("adult")) else None,
               "src": S.SOURCES["acs"]["url"], "sd": RET["acs"]["asOf"], "add": "b41-acs"}
        new = {k: v for k, v in new.items() if v is not None}
        H.append(new); have.add(nid); by_state[new["s"]].append(new); added.append(new)
    log["acs"][i] = ("matched_added", rec, {"score": 9, "sim": None, "d_m": 0, "why": "added from ACS record"}, [nid])
    match[nid]["acs"] = (rec, 9)

# A children's hospital that ACS verified TOGETHER with its adult hospital ("Adult/Children's") but that has no
# row of its own: its pediatric level goes on the adult hospital's row (how HIFLD listed such campuses).
pair_rows = {}
for st, rec, det, ids in log["acs"]:
    if rec.get("part") == "adult" and ids: pair_rows[rec["acs_id"]] = ids
for i, (st, rec, det, ids) in enumerate(log["acs"]):
    if rec.get("part") != "child" or st == "matched" or st == "matched_added": continue
    rows = pair_rows.get(rec["acs_id"])
    if not rows: continue
    log["acs"][i] = ("matched_campus", rec, {"why": "pediatric level placed on the adult campus row"}, rows)
    for rid in rows: match[rid]["acs_peds"] = (rec, 1)

# Second pass: state-list records still unmatched, against rows added above.
added_by_state = collections.defaultdict(list)
for h in added: added_by_state[h["s"]].append(h)
for src in [k for k in log if k != "acs"]:
    for i, (st, rec, det, ids) in enumerate(log[src]):
        if st != "unmatched" or not added_by_state.get(rec["state"]): continue
        rows, st2, det2 = resolve(rec, added_by_state[rec["state"]], allow_city_unique=False)
        if st2 == "matched":
            log[src][i] = ("matched_added", rec, det2, [r["id"] for r in rows])
            for r in rows: put(r["id"], src, rec, det2["score"])

# Heliport match for added rows (same rule as build_dataset: FAA heliport within 1.5 km, <=400 m or a shared name token)
if added:
    hel = json.load(open(os.path.join(args.data, "heliports.json")))["rows"]
    for h in added:
        best, bd = None, 1e9
        for p in hel:
            if abs(p["la"] - h["la"]) > 0.03 or abs(p["lo"] - h["lo"]) > 0.04: continue
            d = hav_m(h["la"], h["lo"], p["la"], p["lo"])
            if d <= 1500 and (d <= 400 or core(p["n"]) & core(h["n"])) and d < bd: best, bd = p, d
        if best: h["faa"], h["faad"] = best["id"], int(bd)

# ---------- decide ----------
def label(src):
    m = S.SOURCES[src]; r = RET[src]
    return f"{m['name']}, list as of {r['asOf']} (checked {r['retrieved']})"
diff = []
stats = collections.Counter()
for h in H:
    old_g, old_p = parse_hifld(h.get("tr"))
    old_tx = h.get("tx") if "add" not in h else None
    st = h.get("s")
    m = match.get(h["id"], {})
    srec = m.get(covered.get(st)) if covered.get(st) else None
    arec = m.get("acs"); apeds = m.get("acs_peds")
    srec = srec[0] if srec else None; arec = arec[0] if arec else None; apeds = apeds[0] if apeds else None
    if apeds:
        if arec is None: arec = dict(apeds, adult=None)
        elif not arec["peds"]: arec = dict(arec, peds=apeds["peds"], campus_child=apeds["name"])
    adult = peds = None; notes = []; used = []
    if srec:
        adult, peds = srec["adult"], srec["peds"]; used.append(srec["src"])
        if peds is None and arec and arec["peds"]:
            peds = arec["peds"]; used.append("acs")
        if srec.get("pedsx") and peds is None: notes.append(srec["pedsx"])
        if srec.get("status"): notes.append(f"Texas DSHS status: {srec['status']}")
        if srec.get("prov") and not srec.get("status"): notes.append("Provisional designation")
        if srec.get("exp") and srec["exp"] < args.today:
            notes.append(f"State list shows designation expiry {srec['exp']}; renewal not confirmed")
            stats["state_expiry_passed"] += 1
        if arec and (arec["adult"] != adult and adult is not None and arec["adult"] is not None):
            stats["state_vs_acs_conflict"] += 1
            diff_note = f"ACS lists adult Level {ROMAN[arec['adult']]}; state list wins"
            notes.append(diff_note)
    elif arec:
        adult, peds = arec["adult"], arec["peds"]; used.append("acs")
        if st in covered: notes.append(f"ACS verified; not matched on the {st} state list")
    child = row_is_child(h)
    if child and adult is not None and peds is None and not (srec and srec["src"] in ("acs",)):
        peds, adult = adult, None          # a children's hospital's level is pediatric
    new = {"tl": adult, "tla": True if adult is not None and used and used[0] in ("acs", "ca", "ny", "wa", "mi") else None,
           "tp": peds, "tx": "; ".join(notes) or None,
           "ts": "; ".join(label(u) if i == 0 else "pediatric level: " + label(u) for i, u in enumerate(used)) or None,
           "tu": True if (old_g or old_p) and adult is None and peds is None else None}
    for k, v in new.items():
        if v is None: h.pop(k, None)
        else: h[k] = v
    # ---- diff vs build 40 (HIFLD-derived) ----
    child_old_p = old_p if old_p else (old_g if child else None)
    child_old_g = None if child else old_g
    newp = peds; newg = adult
    if child: newp, newg = (peds if peds is not None else adult), None if peds is None else adult
    if (newg, newp) != (child_old_g, child_old_p) or "add" in h:
        kind = "added_row" if "add" in h else ("set_unknown" if newg is None and newp is None
                else "new_level" if child_old_g is None and child_old_p is None else "level_change")
        diff.append({"kind": kind, "id": h["id"], "name": h["n"], "city": h.get("c"), "state": st,
                     "old_adult": child_old_g, "old_peds": child_old_p, "new_adult": newg, "new_peds": newp,
                     "source": "+".join(used) or None, "note": new["tx"], "er": h.get("er")})
    stats["rows"] += 1
    stats["level_any"] += (adult is not None or peds is not None)
    stats["from_state_list"] += bool(srec)
    stats["from_acs_only"] += (not srec and bool(arec))

# ---------- write ----------
json.dump(doc, open(hpath, "w"), separators=(",", ":"))
meta_p = os.path.join(args.data, "dataset_meta.json")
meta = json.load(open(meta_p))
lvl = collections.Counter()
for h in H:
    if h.get("tl"): lvl[h["tl"]] += 1
cov = meta["coverage"]
cov["total"] = len(H)
cov["level_any"] = sum(1 for h in H if h.get("tl") or h.get("tp"))
cov["level_general"] = sum(1 for h in H if h.get("tl"))
cov["level_peds"] = sum(1 for h in H if h.get("tp"))
cov["level_I_II_general"] = lvl[1] + lvl[2]
for k, v in ROMAN.items(): cov[f"general_level_{v}"] = lvl[k]
cov["trauma_unverified_hifld_level"] = sum(1 for h in H if h.get("tu"))
cov.pop("other_designation_text_only", None)
meta["sources"]["hifld"]["name"] = "HIFLD Open Hospitals (archived; HIFLD Open was deactivated 2025-08-26)"
meta["sources"]["trauma"] = {
    "name": "Trauma levels: official state designation lists (" + ", ".join(sorted(covered)) + ") and ACS verified trauma centers (national)",
    "dataAsOf": max(r["retrieved"] for r in RET.values()),
    "snapshot": max(r["retrieved"] for r in RET.values()),
    "url": "https://www.facs.org/search/trauma-centers",
    "license": "Public lists of state health departments and the American College of Surgeons; facts only",
    "states": sorted(covered),
    "lists": {k: {"name": S.SOURCES[k]["name"], "url": S.SOURCES[k]["url"], **RET[k]} for k in S.SOURCES},
    "rule": "State list first, ACS second; no current source means no level shown."
}
json.dump(meta, open(meta_p, "w"), indent=1)

# ---------- reports ----------
import csv
with open(os.path.join(args.report, "diff.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(diff[0].keys())); w.writeheader(); w.writerows(sorted(diff, key=lambda d: (d["state"] or "", d["kind"], d["name"])))
with open(os.path.join(args.report, "source_matching.csv"), "w", newline="") as f:
    w = csv.writer(f); w.writerow(["source", "status", "state", "source_name", "adult", "peds", "city", "zip", "matched_ids", "detail"])
    for src, entries in log.items():
        for st, rec, det, ids in entries:
            w.writerow([src, st, rec["state"], rec["name"], rec["adult"], rec["peds"], rec.get("city"), rec.get("zip"), " ".join(ids), json.dumps(det)])
summ = {"stats": dict(stats), "added_rows": len(added),
        "diff_counts": dict(collections.Counter(d["kind"] for d in diff)),
        "diff_counts_by_state": {s: dict(collections.Counter(d["kind"] for d in diff if d["state"] == s)) for s in sorted({d["state"] or "" for d in diff})},
        "source_status": {src: dict(collections.Counter(e[0] for e in entries)) for src, entries in log.items()},
        "coverage": {k: cov[k] for k in cov if k.startswith(("level", "general", "trauma", "total"))}}
json.dump(summ, open(os.path.join(args.report, "summary.json"), "w"), indent=1)
print(json.dumps(summ, indent=1))
