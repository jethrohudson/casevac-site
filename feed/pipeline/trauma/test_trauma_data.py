#!/usr/bin/env python3
"""Build 41 trauma data tests (repo files only). Run from the repo root: python3 tools/trauma/test_trauma_data.py"""
import csv, json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import sources as S
D = "EPMedRoute/Resources/Data"
H = {h["id"]: h for h in json.load(open(f"{D}/hospitals.json"))["rows"]}
meta = json.load(open(f"{D}/dataset_meta.json"))
fails = 0
def check(ok, what):
    global fails
    print(("ok   " if ok else "FAIL ") + what); fails += (not ok)

tx = {r["name"]: r for r in S.parse_tx()}
# Four known Texas cases, checked against the raw DSHS page committed in tools/trauma/raw.
h = H["0019976104"]; r = tx["TEXAS HEALTH HARRIS METHODIST HOSPITAL FORT WORTH"]
check(r["adult"] == 1 and h.get("tl") == 1 and "Texas DSHS" in h.get("ts", ""), "Harris Methodist Fort Worth = DSHS Level I")
h = H["0020276104"]
check(not any("MEDICAL CITY FORT WORTH" == n for n in tx), "Medical City Fort Worth is not on the DSHS list (as of 2026-12-03)")
check(h.get("tl") is None and h.get("tp") is None and not h.get("tu"), "Medical City Fort Worth level left blank")
h = H["0020376115"]; r = tx["TEXAS HEALTH HUGULEY HOSPITAL"]
check(r["adult"] == 3 and r["status"] == "CONTINGENT" and h.get("tl") == 3 and "CONTINGENT" in h.get("tx", ""), "Huguley = DSHS Level III, contingent")
h = H["0003578756"]
check(not any("HEART HOSPITAL" in n for n in tx) and h.get("tl") is None and h.get("tu") is True and h.get("tr") == "LEVEL IV",
      "Heart Hospital of Austin: not on DSHS list, blank + unverified")

# Build 41 phase 1 (state lists added Dec 5): one adult + one pediatric entry for the same hospital combine,
# hand-matched rows land on the right building, and out-of-state entries on a state's list are not applied.
check(H["0000455415"].get("tl") == 1 and H["0000455415"].get("tp") == 1 and "Minnesota MDH" in H["0000455415"]["ts"],
      "Hennepin: MN adult Level I + pediatric Level I combined")
check(H["0002797223"].get("tl") == 1 and H["0002797223"].get("tp") == 1, "OHSU: OR adult Level I + Doernbecher pediatric Level I")
check(H["0006929425"].get("tp") == 1, "MUSC: ACS pediatric Level I kept alongside the adult record")
check(H["0105668124"].get("tl") == 1 and not H["0009968131"].get("tl"), "Bergan Mercy level on 7500 Mercy Rd, not the 415 S 25th Ave row")
check(H["0003072205"].get("tl") == 1 and "Arkansas" in H["0003072205"]["ts"], "UAMS = Arkansas Level I")
il_oos = [r for r in S.parse_il() if r["state"] != "IL"]
check(len(il_oos) >= 5 and all(r["state"] in ("MO", "IN", "WI") for r in il_oos), "IL list's MO/IN/WI hospitals tagged out of state")
check(all(r["state"] == "MN" or r["state"] in ("ND", "SD", "WI") for r in S.parse_mn()), "MN list's ND/SD/WI hospitals tagged out of state")
check(not any(r["name"].startswith("Dignity Health- Mercy Gilbert") for r in S.parse_az()), "AZ 'Initial / Pending' entry not used")
check(not any(r["name"].startswith("Boundary Community") or r["name"].startswith("Clearwater Valley") for r in S.parse_id()),
      "ID pending (Level IV*) entries not used")

# Invariants
lv = [h for h in H.values() if h.get("tl") or h.get("tp")]
check(all(h.get("ts") for h in lv), f"all {len(lv)} levelled rows name a current source")
check(all(not (h.get("tl") or h.get("tp")) and h.get("tr") for h in H.values() if h.get("tu")), "unverified rows: no level, HIFLD text kept")
check(all(not h.get("tl") for h in H.values() if h.get("t") == "CHILDREN"), "children's hospitals: pediatric field only")
check(H["0010579201"].get("t") != "CHILDREN" and H["0010579201"].get("tl") == 4, "Childress Regional: typed general, adult Level IV (DSHS)")
matched = set()
for m in csv.DictReader(open("tools/trauma/report/source_matching.csv")):
    if m["status"].startswith("matched"): matched |= set(m["matched_ids"].split())
check(all(h["id"] in matched for h in lv), "every levelled row is matched to a source record in the report")
check(meta["coverage"]["level_any"] == len(lv), "coverage.level_any = levelled rows")
src = meta["sources"]["trauma"]
check(src["dataAsOf"] == "2026-12-05" and "tx" in src["lists"], "dataset_meta sources.trauma present")
# DataUpdater.dataDate(fromMeta:) = max(cms.modified, hifld.dataAsOf, faa.effective, trauma.dataAsOf)
s = meta["sources"]
dd = max(x for x in [s["cms"].get("modified"), s["hifld"].get("dataAsOf"), s["faa"].get("effective"), src.get("dataAsOf")] if x)
check(dd > "2026-10-01", f"bundled data date {dd} is newer than the live feed v1 (2026-10-01), so a fresh install keeps it")
print("ALL TRAUMA DATA CHECKS PASSED" if not fails else f"{fails} FAILED"); sys.exit(1 if fails else 0)
