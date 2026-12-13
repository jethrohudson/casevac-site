#!/usr/bin/env python3
"""Parsers for the official trauma-center lists cached in tools/trauma/raw/.

Each parser returns a list of records (dicts) with:
  src     source key (see SOURCES)
  state   2-letter state of the facility
  name    facility name as printed by the source
  adult   adult / general level 1-5, or None
  peds    pediatric level 1-5, or None
  pedsx   pediatric designation text when the source names one without a level (e.g. FL "Pediatric")
  city, zip, addr, county, lat, lon   whatever the source states (None otherwise)
  prov    True when the source marks the designation provisional / contingent
  exp     designation expiry (YYYY-MM-DD) when stated
Nothing is inferred: a level is set only when the source prints it.
"""
import csv, html, json, os, re, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "raw")
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5}
RN = r"(IV|V|I{1,3})"

# key -> metadata. 'kind': state = official state designation list (legal basis), acs = ACS verification.
SOURCES = {
    "acs": {"kind": "acs", "name": "American College of Surgeons, verified trauma centers (Trauma VRC), national",
            "url": "https://www.facs.org/search/trauma-centers", "file": "acs_verified_trauma_centers.json"},
    "tx": {"kind": "state", "state": "TX", "name": "Texas DSHS designated trauma facilities",
           "url": "https://www.dshs.texas.gov/dshs-ems-trauma-systems/trauma-system-development/texas-trauma-facilities",
           "file": "tx_dshs_trauma_facilities.html"},
    "ca": {"kind": "state", "state": "CA", "name": "California EMSA, ACS verified and LEMSA designated trauma centers",
           "url": "https://emsa.ca.gov/wp-content/uploads/sites/71/2025/12/California-Designated-ACS-Verified-Trauma-Centers-12.02.25.pdf",
           "file": "ca_emsa_trauma_centers.pdf"},
    "fl": {"kind": "state", "state": "FL", "name": "Florida DOH designated trauma centers (DOH ArcGIS layer)",
           "url": "https://services1.arcgis.com/CY1LXxl9zlJeBuRZ/arcgis/rest/services/Florida_Designated_Trauma_Centers/FeatureServer/0",
           "file": "fl_doh_designated_trauma_centers.json"},
    "ny": {"kind": "state", "state": "NY", "name": "New York State DOH trauma centers",
           "url": "https://www.health.ny.gov/professionals/ems/state_trauma/trauma2.htm", "file": "ny_doh_trauma_centers.html"},
    "ia": {"kind": "state", "state": "IA", "name": "Iowa HHS verified trauma centers",
           "url": "https://hhs.iowa.gov/media/10943/download?inline=", "file": "ia_hhs_verified_trauma_centers.pdf"},
    "wa": {"kind": "state", "state": "WA", "name": "Washington DOH trauma designated services (DOH 530-101)",
           "url": "https://www.doh.wa.gov/sites/default/files/2022-02/530101.pdf", "file": "wa_doh_trauma_designated_services.pdf"},
    "mi": {"kind": "state", "state": "MI", "name": "Michigan MDHHS designated trauma hospitals",
           "url": "https://www.michigan.gov/mdhhs/-/media/Project/Websites/mdhhs/Trauma/Designation/Designation-List/List-of-Designated-Trauma-Facilities-9126.pdf",
           "file": "mi_mdhhs_designated_trauma_facilities.pdf"},
    "al": {"kind": "state", "state": "AL", "name": "Alabama ADPH trauma centers (Alabama Trauma and Health System)",
           "url": "https://www.alabamapublichealth.gov/aths/trauma-center-levels.html", "file": "al_adph_trauma_centers.html"},
    "mn": {"kind": "state", "state": "MN", "name": "Minnesota MDH designated trauma hospitals",
           "url": "https://www.health.state.mn.us/facilities/traumasystem/documents/trauma_hospital_contacts.csv",
           "file": "mn_mdh_trauma_hospitals.csv"},
    "il": {"kind": "state", "state": "IL", "name": "Illinois IDPH trauma centers by region",
           "url": "https://idph.illinois.gov/DPHPublicInformation/api/EMS/getEMSTraumaCenters?region=",
           "file": "il_idph_trauma_centers.json"},
    "wi": {"kind": "state", "state": "WI", "name": "Wisconsin DHS trauma care system hospitals (DHS trauma map layer)",
           "url": "https://uatdhsgis.wi.gov/server/rest/services/Hosted/Wisconsin_Hospitals/FeatureServer/1",
           "file": "wi_dhs_hospitals_trauma.json"},
    "ks": {"kind": "state", "state": "KS", "name": "Kansas KDHE trauma centers (KDHE ArcGIS layer)",
           "url": "https://services9.arcgis.com/Q6wTdPdCh608iNrJ/arcgis/rest/services/Kansas_Trauma_Centers_(Public)/FeatureServer/1",
           "file": "ks_kdhe_trauma_centers.json"},
    "ar": {"kind": "state", "state": "AR", "name": "Arkansas Department of Health designated trauma centers",
           "url": "https://healthy.arkansas.gov/wp-content/uploads/Designated-Trauma-Centers-10-20-2026.pdf",
           "file": "ar_adh_designated_trauma_centers.pdf"},
    "ne": {"kind": "state", "state": "NE", "name": "Nebraska DHHS trauma designated hospitals",
           "url": "https://dhhs.ne.gov/OEHS%20Program%20Documents/Trauma%20Designated%20Hospitals.pdf",
           "file": "ne_dhhs_trauma_designated_hospitals.tsv"},
    "az": {"kind": "state", "state": "AZ", "name": "Arizona ADHS state designated trauma centers",
           "url": "https://www.azdhs.gov/documents/preparedness/emergency-medical-services-trauma-system/trauma/az-designated-trauma-centers.pdf",
           "file": "az_adhs_designated_trauma_centers.pdf"},
    "or": {"kind": "state", "state": "OR", "name": "Oregon Health Authority trauma hospitals",
           "url": "https://www.oregon.gov/oha/PH/PROVIDERPARTNERRESOURCES/EMS/Documents/Oregon-Trauma-Hospitals.xlsx",
           "file": "or_oha_trauma_hospitals.csv"},
    "id": {"kind": "state", "state": "ID", "name": "Idaho DHW Time Sensitive Emergency facility designations",
           "url": "https://healthandwelfare.idaho.gov/providers/idaho-time-sensitive-emergency/idaho-tse-facility-designations",
           "file": "id_dhw_tse_facility_designations.html"},
    "ut": {"kind": "state", "state": "UT", "name": "Utah Bureau of EMS list of Utah trauma centers",
           "url": "https://ems.utah.gov/operations-and-response/specialty-care-vulnerable-populations/stroke-stemi-trauma-systems/",
           "file": "ut_bems_trauma_systems.html"},
    "mo": {"kind": "state", "state": "MO", "name": "Missouri DHSS hospital layer, TCD trauma designations",
           "url": "https://gis.mo.gov/arcgis/rest/services/DHSS/medicalFacility/MapServer/0",
           "file": "mo_dhss_hospitals_tcd.json"},
}

def _r(src, state, name, **kw):
    d = {"src": src, "state": state, "name": " ".join(name.split()), "adult": None, "peds": None, "pedsx": None,
         "city": None, "zip": None, "addr": None, "county": None, "lat": None, "lon": None, "prov": False, "exp": None}
    d.update(kw)
    return d

def _txt(fname):
    """pdftotext -layout output, cached next to the PDF."""
    pdf = os.path.join(RAW, fname); txt = pdf[:-4] + ".txt"
    if not os.path.exists(txt) or os.path.getmtime(txt) < os.path.getmtime(pdf):
        os.system(f"pdftotext -layout '{pdf}' '{txt}'")
    return open(txt, encoding="utf-8").read()

def _cells(row):
    return [html.unescape(" ".join(re.sub(r"<[^>]+>", " ", c).split())) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)]

def _mdy(s):
    m = re.match(r"\s*(\d{1,2})/(\d{1,2})/(\d{2,4})", s or "")
    if not m: return None
    y = int(m.group(3)); y += 2000 if y < 100 else 0
    return f"{y:04d}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"

def is_childrens(name):
    return bool(re.search(r"CHILDREN|CHILDRENS|CHILD'S|PEDIATRIC", (name or "").upper().replace("’", "'")))

# ---------------------------------------------------------------- ACS
def parse_acs():
    out = []
    for inst in json.load(open(os.path.join(RAW, SOURCES["acs"]["file"])))["results"]:
        for c in inst["childInstitutions"]:
            if c.get("companyType") != "Trauma" or c.get("country") not in ("United States", None, ""): continue
            adult = peds = None
            for p in c["programs"]:
                if p.get("alias") != "Trauma": continue
                for l in p.get("levels") or []:
                    m = re.match(r"Level " + RN + r"\b(.*)", l)
                    if not m: continue
                    v = ROMAN[m.group(1)]
                    if "Pediatric" in m.group(2): peds = v if peds is None else min(peds, v)
                    else: adult = v if adult is None else min(adult, v)
            if adult is None and peds is None: continue
            lp = c.get("locationPoint") or {}
            kw = dict(addr=c.get("addressLine1"), city=c.get("city"), zip=(c.get("zipCode") or "")[:5] or None,
                      lat=lp.get("latitude"), lon=lp.get("longitude"), acs_id=c.get("id"))
            parts = [p.strip() for p in c["name"].split("/")]
            if len(parts) == 2 and adult and peds and sum(is_childrens(p) for p in parts) == 1:
                # "Adult hospital/Children's hospital" verified together: adult level to one, pediatric to the other
                a_nm, c_nm = (parts if is_childrens(parts[1]) else parts[::-1])
                out.append(_r("acs", c.get("stateAbbreviation") or "", a_nm, adult=adult, part="adult", **kw))
                out.append(_r("acs", c.get("stateAbbreviation") or "", c_nm, peds=peds, part="child", **kw))
                continue
            out.append(_r("acs", c.get("stateAbbreviation") or "", c["name"], adult=adult, peds=peds, **kw))
    return out

# ---------------------------------------------------------------- Texas
def parse_tx():
    s = open(os.path.join(RAW, SOURCES["tx"]["file"]), encoding="utf-8").read()
    out = []
    for lvl, t in enumerate(re.findall(r"<table.*?</table>", s, re.S), start=1):
        rows = re.findall(r"<tr.*?</tr>", t, re.S)
        hdr = _cells(rows[0])
        assert hdr[:6] == ["FACILITY", "CONTINGENT", "EXPIRATION DATE", "TSA", "CITY (TX)", "ZIP"], hdr
        for r in rows[1:]:
            c = _cells(r)
            if len(c) < 6 or not c[0]: continue
            ch = is_childrens(c[0])     # Texas lists pediatric facilities in the same four levels
            out.append(_r("tx", "TX", c[0], adult=None if ch else lvl, peds=lvl if ch else None,
                          city=c[4], zip=c[5][:5], prov=bool(c[1].strip()),
                          exp=_mdy(c[2]), status=(c[1].strip() or None)))
    assert len(out) > 250, len(out)
    return out

# ---------------------------------------------------------------- California (text layout, 4 level columns)
CA_COUNTIES = ("Alameda Alpine Amador Butte Calaveras Colusa|Contra Costa|Del Norte|El Dorado|Fresno Glenn Humboldt Imperial Inyo Kern Kings "
    "Lake Lassen|Los Angeles|Madera Marin Mariposa Mendocino Merced Modoc Mono Monterey Napa Nevada Orange Placer Plumas Riverside "
    "Sacramento|San Benito|San Bernardino|San Diego|San Francisco|San Joaquin|San Luis Obispo|San Mateo|Santa Barbara|Santa Clara|"
    "Santa Cruz|Shasta Sierra Siskiyou Siskyou Solano Sonoma Stanislaus Sutter Tehama Trinity Tulare Tuolumne Ventura Yolo Yuba")
CA_COUNTIES = [c for chunk in CA_COUNTIES.split("|") for c in ([chunk] if " " in chunk.strip() and chunk.strip() in
    ("Contra Costa", "Del Norte", "El Dorado", "Los Angeles", "San Benito", "San Bernardino", "San Diego", "San Francisco",
     "San Joaquin", "San Luis Obispo", "San Mateo", "Santa Barbara", "Santa Clara", "Santa Cruz") else chunk.split())]
def parse_ca():
    out = []
    cols = name_col = county_col = None
    for line in _txt(SOURCES["ca"]["file"]).splitlines():
        if "ACS Verification -" in line:
            cols = [m.start() for m in re.finditer(r"ACS Verification -|Local Designation -", line)]
            continue
        if line.lstrip().startswith("Local EMS Agency"):
            name_col, county_col = line.index("Trauma Center"), line.index("County"); continue
        if not cols or name_col is None or not line.strip(): continue
        if any(x in line for x in ("California Emergency", "Disclosure", "Updated", "centers are categorized", "levels to EMSA")): continue
        levels = [(m.start(), ROMAN[m.group(1)]) for m in re.finditer(r"(?<=\s)" + RN + r"(?=\s|$)", line) if m.start() >= cols[0] - 6]
        if not levels: continue
        pre = line[:levels[0][0]].rstrip()
        chunks = [c for c in re.split(r"\s{2,}", pre.strip()) if c]
        rest = " ".join(chunks[1:]) if len(chunks) > 1 else chunks[0]
        rest = re.sub(r"^(Bay Area|Central|North|Southwest|Southeast|South|East|West)\s+", "", rest)
        m = re.match(r"(" + "|".join(sorted(CA_COUNTIES, key=len, reverse=True)) + r")\s+(.*)$", rest)
        if not m: raise ValueError("CA row without county: " + line)
        county, nm = m.group(1).replace("Siskyou", "Siskiyou"), m.group(2).strip()
        vals = {}
        for pos, v in levels:
            vals[min(range(4), key=lambda i: abs(cols[i] - pos))] = v
        acs_a, loc_a, acs_p, loc_p = (vals.get(i) for i in range(4))
        note = f"ACS adult {acs_a} / local adult {loc_a} / ACS peds {acs_p} / local peds {loc_p}"
        if "/" in nm:      # "Adult hospital/Children's hospital" printed on one row: split it
            a_nm, c_nm = [x.strip() for x in nm.split("/", 1)]
            out.append(_r("ca", "CA", a_nm, adult=loc_a or acs_a, county=county, note=note))
            out.append(_r("ca", "CA", c_nm, peds=loc_p or acs_p, county=county, note=note))
            continue
        out.append(_r("ca", "CA", nm, adult=loc_a or acs_a, peds=loc_p or acs_p, county=county, note=note))
    assert len(out) > 70, len(out)
    return out

# ---------------------------------------------------------------- Florida (ArcGIS layer)
def parse_fl():
    out = []
    for f in json.load(open(os.path.join(RAW, SOURCES["fl"]["file"])))["features"]:
        a = f["attributes"]; t = (a.get("Type") or "").strip()
        m = re.search(r"Level " + RN + r"\b", t)
        adult = ROMAN[m.group(1)] if m else None
        pedsx = "Pediatric trauma center (Florida DOH)" if "Pediatric" in t else None
        out.append(_r("fl", "FL", a["Name"].strip(), adult=adult, pedsx=pedsx, prov="Provisional" in t,
                      addr=a.get("Address"), city=a.get("City"), zip=str(a.get("Zip") or "")[:5] or None,
                      county=a.get("County"), lat=a.get("Latitude"), lon=a.get("Longitude"),
                      exp=_mdy(a.get("Trauma_Certification_Expiration")), note=t))
    return out

# ---------------------------------------------------------------- New York
def parse_ny():
    s = open(os.path.join(RAW, SOURCES["ny"]["file"]), encoding="utf-8").read()
    out = []
    for r in re.findall(r"<tr.*?</tr>", s, re.S)[1:]:
        c = _cells(r)
        if len(c) < 8: continue
        name, pfi, county, addr, _, _, ad, pd = c[:8]
        m = re.search(r",?\s*([A-Z]{2})\s+(\d{5})", addr)
        st = m.group(1) if m else None
        zp = m.group(2) if m else None
        if st != "NY": continue        # partner centers in VT / PA / NJ are not NY designations
        def lv(x):
            m = re.search(r"Level " + RN + r"\b", x or ""); return ROMAN[m.group(1)] if m else None
        out.append(_r("ny", "NY", name, adult=lv(ad), peds=lv(pd), addr=addr.split(",")[0], zip=zp, county=county,
                      prov=("Provisional" in ad or "Provisional" in pd), note=f"adult {ad} / peds {pd}"))
    assert len(out) > 40, len(out)
    return out

# ---------------------------------------------------------------- Iowa
def parse_ia():
    out, lvl = [], None
    for line in _txt(SOURCES["ia"]["file"]).splitlines():
        m = re.match(r"\s*Level " + RN + r" - ", line)
        if m: lvl = ROMAN[m.group(1)]; continue
        if lvl is None or not line.strip() or "Updated" in line or "Verified Trauma Centers" in line: continue
        parts = [p for p in re.split(r"\s{2,}", line.strip()) if p]
        if parts and re.fullmatch(r"\d+", parts[0]): parts = parts[1:]
        if len(parts) < 4 or parts[0] in ("Service", "Area"): continue
        name, city, county = parts[0], parts[1], parts[2]
        ch = is_childrens(name)
        out.append(_r("ia", "IA", name, adult=None if ch else lvl, peds=lvl if ch else None, city=city, county=county))
    assert len(out) > 100, len(out)
    return out

# ---------------------------------------------------------------- Washington
REGION = r"^\s*(North Central|South Central|Northwest|Southwest|Central|North|South|East|West)?\s+"
def parse_wa():
    out = []
    for line in _txt(SOURCES["wa"]["file"]).splitlines():
        if not line.strip() or "Department of Health" in line or "Designation" in line or "Facility" in line \
           or line.startswith("DOH") or "request this" in line or "Relay" in line or re.match(r"\s*(Adult|May \d{4})", line):
            continue
        rest = re.sub(REGION, " ", line, count=1)
        adult = peds = None; codes = []
        while True:
            m = re.match(r"\s*(?:" + RN + r"\s?(PR|P|R)?|/)(?=\s)", rest)
            if not m: break
            codes.append(m.group(0).strip())
            if m.group(1):
                v = ROMAN[m.group(1)]; suf = m.group(2)
                if suf is None: adult = v
                elif suf == "P": peds = v
            rest = rest[m.end():]
        parts = [p for p in re.split(r"\s{2,}", rest.strip()) if p]
        if not codes or len(parts) < 2: continue
        city = parts[-1]; name = " ".join(parts[:-1])
        st = "ID" if city.endswith(", ID") else "WA"
        if adult is None and peds is None: continue      # rehab-only designation
        out.append(_r("wa", st, name, adult=adult, peds=peds, city=city.replace(", ID", ""), note=" ".join(codes)))
    assert len(out) > 75, len(out)
    return out

# ---------------------------------------------------------------- Michigan
def parse_mi():
    out, adult_col = [], None
    for line in _txt(SOURCES["mi"]["file"]).splitlines():
        if line.startswith("Hospital Name"):
            adult_col, peds_col = line.index("Adult"), line.index("Peds"); continue
        if adult_col is None: continue
        m_exp = re.search(r"\s(\w{1,3})\s+(\d{1,2}/\d{1,2}/\d{2,4})\s*$", line)
        lv = [(m.start(), ROMAN[m.group(1)]) for m in re.finditer(r"Level " + RN + r"\b", line)]
        if not lv or not m_exp: continue
        head = line[:lv[0][0]].rstrip()
        parts = [p for p in re.split(r"\s{2,}", head.strip()) if p]
        if len(parts) < 2: continue
        adult = peds = None
        for pos, v in lv:
            if abs(pos - adult_col) <= abs(pos - peds_col): adult = v
            else: peds = v
        out.append(_r("mi", "MI", " ".join(parts[:-1]), adult=adult, peds=peds, city=parts[-1], exp=_mdy(m_exp.group(2))))
    assert len(out) > 90, len(out)
    return out

# ---------------------------------------------------------------- Alabama
def parse_al():
    s = open(os.path.join(RAW, SOURCES["al"]["file"]), encoding="utf-8").read()
    s = s[:s.index("Out of State Trauma Centers")]
    out = []
    for sec in re.finditer(r"<h2>Level " + RN + r"</h2>(.*?)(?=<h2>|$)", s, re.S):
        lvl = ROMAN[sec.group(1)]
        for li in re.findall(r"<li>(.*?)</li>", sec.group(2), re.S):
            txt = html.unescape(" ".join(re.sub(r"<[^>]+>", " ", li).split()))
            m = re.match(r"(.+?)\s+-\s+(.+?),\s*AL\b", txt)
            if not m: continue
            g = re.search(r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)", li)
            ch = is_childrens(m.group(1))
            out.append(_r("al", "AL", m.group(1), adult=None if ch else lvl, peds=lvl if ch else None, city=m.group(2),
                          lat=float(g.group(1)) if g else None, lon=float(g.group(2)) if g else None))
    assert len(out) > 40, len(out)
    return out


# ================================================================ build 41, phase 1 additions
def _raw(key, enc="utf-8"):
    return os.path.join(RAW, SOURCES[key]["file"])

def _lv(s):
    """'Level 2' / 'Level II' / 'II' -> 2; None when no level."""
    m = re.search(r"(?:Level\s+)?\b(" + RN[1:-1] + r"|[1-5])\b", (s or "").strip())
    if not m: return None
    v = m.group(1)
    return int(v) if v.isdigit() else ROMAN[v]

def _merc(x, y):
    import math
    return (math.degrees(2 * math.atan(math.exp(y / 6378137.0)) - math.pi / 2), math.degrees(x / 6378137.0))

def _child_split(src, st, name, lvl, **kw):
    ch = is_childrens(name)
    return _r(src, st, name, adult=None if ch else lvl, peds=lvl if ch else None, **kw)

# ---------------------------------------------------------------- Minnesota (CSV, one row per hospital after contact columns dropped)
def parse_mn():
    out = []
    for r in csv.DictReader(open(_raw("mn"), encoding="utf-8")):
        d = r["Designation Level"].strip()
        lvl = _lv(d)
        if lvl is None: continue                 # "Undesignated"
        kw = dict(addr=r["Address"], city=r["City"], zip=r["Postal Code"][:5])
        st = (r["State"] or "MN").strip()          # the MN list includes ND / SD / WI hospitals in its RTACs
        if "Pediatric" in d: out.append(_r("mn", st, r["Hospital"], peds=lvl, **kw))
        else: out.append(_r("mn", st, r["Hospital"], adult=lvl, **kw))
    assert len(out) > 120, len(out)
    return out

# ---------------------------------------------------------------- Illinois (IDPH API JSON)
def parse_il():
    out = []
    for c in json.load(open(_raw("il")))["centers"]:
        d = c["Designation"]; adult = peds = None
        for part in d.split(" and "):
            lvl = _lv(part)
            if "Pediatric" in part: peds = lvl
            else: adult = lvl
        out.append(_r("il", (c.get("FacilityState") or "IL").strip(), c["FacilityName"], adult=adult, peds=peds, addr=c["FacilityAddress"], city=c["FacilityCity"],
                      zip=(c["FacilityZip"] or "")[:5], lat=c.get("Latitude"), lon=c.get("Longitude")))
    assert len(out) > 50, len(out)
    return out

# ---------------------------------------------------------------- Wisconsin (DHS map layer; levels I-IV, no separate pediatric field)
def parse_wi():
    out = []
    for f in json.load(open(_raw("wi")))["features"]:
        a = f["attributes"]; lvl = _lv(a.get("trauma_level"))
        if lvl is None: continue                 # Unclassified / N/A
        ch = a.get("facility_type") == "Children's" or is_childrens(a["facility_name"])
        out.append(_r("wi", "WI", a["facility_name"], adult=None if ch else lvl, peds=lvl if ch else None, addr=a.get("address"),
                      city=a.get("city"), zip=(a.get("zip") or "")[:5], county=a.get("county"), lat=a.get("lat"), lon=a.get("lon")))
    assert len(out) > 90, len(out)
    return out

# ---------------------------------------------------------------- Kansas (KDHE layer; address is one string, geometry Web Mercator)
def parse_ks():
    out = []
    for f in json.load(open(_raw("ks")))["features"]:
        a = f["attributes"]; lvl = _lv(a["USER_Designation_Level"])
        if lvl is None: continue
        # USER_Address is "street city, KS zip" in one string; the street/city boundary is not marked, so only the ZIP and the
        # point are used for matching (plus the name)
        m = re.search(r"\bKS\.?\s+(\d{5})", a["USER_Address"])
        lat, lon = _merc(f["geometry"]["x"], f["geometry"]["y"])
        out.append(_child_split("ks", "KS", a["USER_Facility"], lvl, zip=m.group(1) if m else None, lat=lat, lon=lon))
    assert len(out) > 30, len(out)
    return out

# ---------------------------------------------------------------- Arkansas (PDF, grouped by level; out-of-state centers skipped)
def _wrapped_rows(lines, row_re):
    """Yield (name, match) for layout rows where a long name wraps: first part on the line above the data row,
    tail on the line below (the data row itself then has an empty name cell)."""
    pend = []; await_tail = None
    for line in lines:
        s = line.strip()
        m = row_re.match(line)
        if m:
            if await_tail: yield await_tail; await_tail = None
            if m.group(1).strip():
                pend = []; yield [m.group(1).strip(), m]
            else:
                await_tail = [" ".join(pend), m]; pend = []
            continue
        if not s:
            continue
        if s.startswith("__HDR__"):
            if await_tail: yield await_tail; await_tail = None
            pend = []; continue
        if await_tail:
            await_tail[0] = (await_tail[0] + " " + s).strip(); yield await_tail; await_tail = None; continue
        pend.append(s)
    if await_tail: yield await_tail

def parse_ar():
    t = _txt(SOURCES["ar"]["file"]).replace("’", "'").replace("–", "-")
    row = re.compile(r"\s*(.*?)\s{2,}([A-Za-z .]+), ([A-Z]{2})\s{2,}([A-Z][a-z]+ \d{4})\s*$")
    out = []
    parts = re.split(r"\n\s*Level ((?:I\s?){1,3}|I\s?V|V)\s*\(\d+\)\*?", t)
    for lv_txt, body in zip(parts[1::2], parts[2::2]):
        lvl = ROMAN[lv_txt.replace(" ", "")]
        lines = ["__HDR__" if re.match(r"\s*(Hospital Name|\*Number|Designated Trauma|\(Alphabetical|Last Updated)", l) else l
                 for l in body.splitlines()]
        for name, m in _wrapped_rows(lines, row):
            if m.group(3) != "AR": continue
            name = re.sub(r"\s*\([A-Z]+\)", "", name).strip()
            out.append(_child_split("ar", "AR", name, lvl, city=m.group(2).strip()))
    assert len(out) > 40, len(out)      # 46 Arkansas centers on the 2026-10-20 list (plus 5 out-of-state, skipped)
    return out

# ---------------------------------------------------------------- Nebraska (transcribed TSV of the DHHS PDF)
def parse_ne():
    out = []
    for line in open(_raw("ne"), encoding="utf-8"):
        if line.startswith("#") or line.startswith("level\t"): continue
        lv, name, city = line.rstrip("\n").split("\t")
        adult = peds = None
        for part in lv.split(" / "):
            if "Pediatric" in part: peds = _lv(part)
            else: adult = _lv(part)
        out.append(_r("ne", "NE", name, adult=adult, peds=peds, city=city))
    assert len(out) > 45, len(out)
    return out

# ---------------------------------------------------------------- Arizona (PDF, grouped by level; 'Initial / Pending' not yet designated)
def parse_az():
    t = _txt(SOURCES["az"]["file"]).replace("’", "'").replace("–", "-").replace("\u200b", "")
    t = t[:t.index("*Application Pending")]
    row = re.compile(r"\s*(.*?)\s{2,}(.+?),\s*([A-Za-z .]+?),?\s+AZ\.?\s+(\d{5})\s+(\S+)\s+(\S+)\s*$")
    parts = re.split(r"\n\s*Level (IV|I{1,3})( Pediatric)? Trauma Centers\**", t)
    out = []
    for lv_txt, ped, body in zip(parts[1::3], parts[2::3], parts[3::3]):
        lvl = ROMAN[lv_txt]
        lines = ["__HDR__" if re.match(r"\s*(Page \d|Effective|Health Care Institution|Date\b)", l) else l for l in body.splitlines()]
        for name, m in _wrapped_rows(lines, row):
            if m.group(5) == "Initial": continue                        # initial designation pending: not designated yet
            exp = None if m.group(6).startswith("*") else _mdy(m.group(6))  # '*' renewal pending: designation continues (R9-25-1303E)
            ch = bool(ped) or is_childrens(name)
            out.append(_r("az", "AZ", name, adult=None if ch else lvl, peds=lvl if ch else None, addr=m.group(2),
                          city=m.group(3).strip(), zip=m.group(4), exp=exp))
    assert len(out) > 50, len(out)
    return out

# ---------------------------------------------------------------- Oregon (OHA xlsx saved as CSV)
def parse_or():
    out = []
    for r in csv.DictReader(open(_raw("or"), encoding="utf-8")):
        lvl = _lv(r["Trauma Level"])
        if not r["Trauma Hospital Name"].strip() or lvl is None: continue
        st = "CA" if r["City"].strip() == "Crescent City" else "OR"   # OHA lists Sutter Coast (Crescent City, CA) in ATAB 5
        out.append(_child_split("or", st, r["Trauma Hospital Name"], lvl, city=r["City"]))
    assert len(out) > 40, len(out)
    return out

# ---------------------------------------------------------------- Idaho (TSE region tables; '*' = pending application, not used)
def parse_id():
    s = open(_raw("id"), encoding="utf-8").read()
    out = []
    for t in re.findall(r"<table.*?</table>", s, re.S):
        rows = [_cells(r) for r in re.findall(r"<tr.*?</tr>", t, re.S)]
        if not rows or rows[0][:2] != ["FACILITY", "TRAUMA"]: continue
        for c in rows[1:]:
            if len(c) < 2 or "*" in c[1]: continue
            lvl = _lv(c[1])
            if lvl is None: continue
            name, _, city = c[0].rpartition(" - ")
            out.append(_child_split("id", "ID", name or c[0], lvl, city=city or None))
    assert len(out) > 20, len(out)
    return out

# ---------------------------------------------------------------- Utah (BEMS page accordion list, names only)
def parse_ut():
    s = open(_raw("ut"), encoding="utf-8").read()
    i = s.index("List of Utah Trauma Centers"); s = s[i:s.index("The Utah Trauma System, which", i)]
    txt = html.unescape(re.sub(r"<[^>]+>", "\n", s))
    out = []; lvl = None
    for line in [l.strip() for l in txt.splitlines() if l.strip()]:
        m = re.fullmatch(r"Level (IV|I{1,3})", line)
        if m: lvl = ROMAN[m.group(1)]; continue
        if lvl is None or line.startswith("Click") or line.startswith("List of"): continue
        out.append(_child_split("ut", "UT", line, lvl))
    assert len(out) > 35, len(out)
    return out

# ---------------------------------------------------------------- Missouri (DHSS hospital layer, Trauma = TCD level 1-3)
def parse_mo():
    out = []
    for f in json.load(open(_raw("mo")))["features"]:
        a = f["attributes"]
        if not a.get("Trauma"): continue
        out.append(_child_split("mo", "MO", a["Facility"], int(a["Trauma"]), addr=a.get("Address"), city=a.get("City"),
                                zip=(a.get("ZIP") or "")[:5], county=a.get("County"), lat=a.get("Latitude"), lon=a.get("Longitude")))
    assert len(out) > 20, len(out)
    return out

PARSERS = {"acs": parse_acs, "tx": parse_tx, "ca": parse_ca, "fl": parse_fl, "ny": parse_ny,
           "ia": parse_ia, "wa": parse_wa, "mi": parse_mi, "al": parse_al,
           "mn": parse_mn, "il": parse_il, "wi": parse_wi, "ks": parse_ks, "ar": parse_ar, "ne": parse_ne, "az": parse_az,
           "or": parse_or, "id": parse_id, "ut": parse_ut, "mo": parse_mo}

def load_all():
    return {k: f() for k, f in PARSERS.items()}

if __name__ == "__main__":
    for k, recs in load_all().items():
        import collections
        print(k, len(recs), dict(collections.Counter((r["adult"], r["peds"]) for r in recs).most_common(8)))
