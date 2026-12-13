#!/usr/bin/env python3
"""Best-effort hourly refresh of the machine-readable official trauma lists (ACS, FL, IL, WI, KS, MO, MN).

For each list: download, sanity-check, and compare with the committed raw copy in trauma/raw/. Only when the
CONTENT changed is the raw file replaced and retrieved.json updated (retrieved = asOf = today, with a note saying the
date is when the feed detected the change, because these endpoints publish no list-level as-of date). A failed or
suspicious download keeps the committed copy; it is not fatal (the other lists and sources still run).
The PDF / HTML lists (TX CA NY IA WA MI AL AR NE AZ OR ID UT) are manual snapshots and are NOT refreshed here.
"""
import csv, datetime, hashlib, io, json, os, subprocess, sys, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "trauma", "raw")
TODAY = datetime.date.today().isoformat()
UA = "Mozilla/5.0 (casevac trauma audit)"
UAB = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

def curl(url, ua, data=None, headers=()):
    cmd = ["curl", "-sSL", "--fail", "-m", "120", "-A", ua]
    for h in headers: cmd += ["-H", h]
    if data is not None: cmd += ["-d", data]
    return subprocess.run(cmd + [url], capture_output=True, check=True, timeout=150).stdout

def arcgis_rows(b):
    d = json.loads(b)
    return d["features"]

# key -> (raw file, fetch(), count-of-records(bytes), canonical(bytes))
def fetch_acs():
    return curl("https://www.facs.org/umbraco/surface/institutionsearchsurface/search", UA,
                data=json.dumps({"SearchTerm": "", "CompanyType": "Trauma", "Pediatric": False, "StateCityZip": "", "Distance": None, "Page": 1, "PageSize": 1000}),
                headers=("Content-Type: application/json",))
def fetch_mn():
    b = curl("https://www.health.state.mn.us/facilities/traumasystem/documents/trauma_hospital_contacts.csv", UAB)
    rows = list(csv.reader(io.StringIO(b.decode("cp1252"))))
    keep, hdr = [], rows[0][:6] + [rows[0][10]]       # contact names / emails are dropped on purpose
    for r in rows[1:]:
        k = r[:6] + [r[10]]
        if k not in keep: keep.append(k)
    o = io.StringIO(); w = csv.writer(o, lineterminator="\r\n"); w.writerow(hdr); w.writerows(keep)
    return o.getvalue().encode("utf-8")

SRC = {
  "acs": ("acs_verified_trauma_centers.json", fetch_acs),
  "fl": ("fl_doh_designated_trauma_centers.json", lambda: curl("https://services1.arcgis.com/CY1LXxl9zlJeBuRZ/arcgis/rest/services/Florida_Designated_Trauma_Centers/FeatureServer/0/query?where=1%3D1&outFields=*&f=json", UA)),
  "il": ("il_idph_trauma_centers.json", lambda: curl("https://idph.illinois.gov/DPHPublicInformation/api/EMS/getEMSTraumaCenters?region=", UAB)),
  "wi": ("wi_dhs_hospitals_trauma.json", lambda: curl("https://uatdhsgis.wi.gov/server/rest/services/Hosted/Wisconsin_Hospitals/FeatureServer/1/query?where=1%3D1&outFields=*&f=json", UAB)),
  "ks": ("ks_kdhe_trauma_centers.json", lambda: curl("https://services9.arcgis.com/Q6wTdPdCh608iNrJ/arcgis/rest/services/Kansas_Trauma_Centers_(Public)/FeatureServer/1/query?where=1%3D1&outFields=USER_Facility,USER_Designation_Level,USER_Address&f=json", UAB)),
  "mo": ("mo_dhss_hospitals_tcd.json", lambda: curl("https://gis.mo.gov/arcgis/rest/services/DHSS/medicalFacility/MapServer/0/query?where=1%3D1&outFields=*&f=json", UAB)),
  "mn": ("mn_mdh_trauma_hospitals.csv", fetch_mn),
}

def canon(name, b):
    if name.endswith(".json"):
        return json.dumps(json.loads(b), sort_keys=True, separators=(",", ":"))
    return b.decode("utf-8").replace("\r\n", "\n")

def n_records(name, b):
    if name.endswith(".csv"): return max(0, len(list(csv.reader(io.StringIO(b.decode("utf-8"))))) - 1)
    d = json.loads(b)
    if isinstance(d, dict):
        for k in ("features", "records", "rows", "data", "Results", "results", "items"):
            if isinstance(d.get(k), list): return len(d[k])
        for v in d.values():
            if isinstance(v, list): return len(v)
        return 0
    return len(d)

ret_path = os.path.join(RAW, "retrieved.json")
RET = json.load(open(ret_path))
changed, kept = [], []
for key, (fname, fetch) in SRC.items():
    path = os.path.join(RAW, fname)
    try:
        new = fetch()
        n_new = n_records(fname, new); old = open(path, "rb").read(); n_old = n_records(fname, old)
        if n_new == 0 or n_new < 0.7 * n_old or n_new > 1.5 * n_old + 5:
            raise RuntimeError(f"record count {n_new} vs committed {n_old}: not trusted")
        if canon(fname, new) == canon(fname, old):
            kept.append(key); print(f"{key}: unchanged ({n_new} records)"); continue
        open(path, "wb").write(new)
        RET[key]["retrieved"] = TODAY; RET[key]["asOf"] = TODAY
        RET[key]["asOfNote"] = f"content change detected by the hourly feed on {TODAY}; this source publishes no list-level as-of date"
        changed.append(key); print(f"{key}: CHANGED ({n_old} -> {n_new} records)")
    except Exception as e:
        kept.append(key); print(f"{key}: refresh skipped, keeping committed copy ({type(e).__name__}: {str(e)[:160]})")
json.dump(RET, open(ret_path, "w"), indent=1)
print("changed:", changed)
