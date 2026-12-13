# Trauma levels (build 41 audit)

Build 40 and earlier showed the trauma level from the archived HIFLD hospital layer (state data mostly from 2023–2024).
Build 41 replaces every level with one confirmed by a **current official list**. If no current list confirms a level,
the app shows **no level** (never a guess).

## Precedence rule
1. **State list** for the hospital's state (the state's legal designation), when we have one:
   AL, AR, AZ, CA, FL, IA, ID, IL, KS, MI, MN, MO, NE, NY, OR, TX, UT, WA, WI (19 states).
2. **ACS verified trauma centers** (national) for states without a list, for pediatric levels a state list doesn't
   give, and for ACS-verified hospitals that aren't on their state list (noted on the hospital as
   "ACS verified; not matched on the XX state list"). If the state list and ACS disagree, the state list wins.
3. Otherwise: **blank**. Rows where HIFLD had a level that no current list confirms get `"tu": true`; the profile says
   "Older HIFLD data listed …, but this facility is not on the current state or ACS trauma lists checked".

Notes kept on the row (`tx`): Texas CONTINGENT / PROBATIONARY status; a state-list expiry date that has passed
("renewal not confirmed"; the level is kept because the state still lists it); Florida "Pediatric" without a level.
Children's hospitals get their level in the pediatric field only. `ts` names the list and its as-of date.

## Sources (all retrieved 2026-12-05; raw copies in `raw/`, dates in `raw/retrieved.json`)
| Key | Source | As of |
|---|---|---|
| tx | Texas DSHS, https://www.dshs.texas.gov/dshs-ems-trauma-systems/trauma-system-development/texas-trauma-facilities | 2026-12-03 |
| acs | American College of Surgeons, https://www.facs.org/search/trauma-centers (JSON endpoint in `fetch_trauma_sources.sh`) | 2026-12-05 |
| ca | California EMSA PDF (Updated 12/2/2025) | 2025-12-02 |
| fl | Florida DOH designated trauma centers (ArcGIS layer linked from floridahealth.gov) | 2026-06-25 |
| ny | New York State DOH trauma centers page | 2026-07 |
| ia | Iowa HHS verified trauma centers PDF | 2025-09 |
| wa | Washington DOH 530-101 trauma designated services | 2026-05 |
| mi | Michigan MDHHS designated trauma facilities | 2026-09-01 |
| al | Alabama ADPH trauma centers | 2026-10-22 |
| mn | Minnesota MDH, https://www.health.state.mn.us/facilities/traumasystem/documents/trauma_hospital_contacts.csv ("updated Dec. 3, 2026"; contact name/email columns dropped from the raw copy) | 2026-12-03 |
| il | Illinois IDPH, https://idph.illinois.gov/DPHPublicInformation/api/EMS/getEMSTraumaCenters?region= (data behind the IDPH "Trauma Centers by Region" page; lastUpdatedDate) | 2026-10-27 |
| wi | Wisconsin DHS trauma map layer, https://uatdhsgis.wi.gov/server/rest/services/Hosted/Wisconsin_Hospitals/FeatureServer/1 (the layer the official map https://dhsgis.wi.gov/dhs/traumacare/ loads; DHS hosts it on its "uat" server; last edit) | 2026-11-05 |
| ks | Kansas KDHE trauma centers ArcGIS layer, https://services9.arcgis.com/Q6wTdPdCh608iNrJ/arcgis/rest/services/Kansas_Trauma_Centers_(Public)/FeatureServer/1 (only facility/level/address fields fetched) | 2026-09-01 |
| ar | Arkansas Dept. of Health PDF, https://healthy.arkansas.gov/wp-content/uploads/Designated-Trauma-Centers-10-20-2026.pdf (out-of-state centers on it skipped) | 2026-10-20 |
| ne | Nebraska DHHS PDF, https://dhhs.ne.gov/OEHS%20Program%20Documents/Trauma%20Designated%20Hospitals.pdf ("last updated on 1/10/2025": about 23 months old, but the newest DHHS posting; transcribed to `ne_dhhs_trauma_designated_hospitals.tsv` without the contact columns) | 2025-01-10 |
| az | Arizona ADHS PDF, https://www.azdhs.gov/documents/preparedness/emergency-medical-services-trauma-system/trauma/az-designated-trauma-centers.pdf (footer 11/20/26; "Initial / Pending" entry not used; "*" renewal-pending entries stay designated per R9-25-1303E) | 2026-11-20 |
| or | Oregon Health Authority XLSX, https://www.oregon.gov/oha/PH/PROVIDERPARTNERRESOURCES/EMS/Documents/Oregon-Trauma-Hospitals.xlsx (saved as CSV too; document modified date) | 2026-05-11 |
| id | Idaho DHW TSE facility designations page, https://healthandwelfare.idaho.gov/providers/idaho-time-sensitive-emergency/idaho-tse-facility-designations ("*" pending applications not used; page modified date) | 2026-11-25 |
| ut | Utah Bureau of EMS page, https://ems.utah.gov/operations-and-response/specialty-care-vulnerable-populations/stroke-stemi-trauma-systems/ (names only, no date on the page; it is the live official list, so as-of = date checked) | 2026-12-05 (checked) |
| mo | Missouri DHSS hospital map service, https://gis.mo.gov/arcgis/rest/services/DHSS/medicalFacility/MapServer/0 (Trauma field maintained by the DHSS Time Critical Diagnosis unit; levels I–III only, 28 centers; no published as-of, so as-of = date checked) | 2026-12-05 (checked) |

Looked at but not used (these states fall back to ACS; HIFLD levels that ACS doesn't confirm stay blank):
- **Pennsylvania**: PTSF list https://www.ptsf.org/wp-content/uploads/2026/11/List-of-Trauma-Centers.pdf. The site serves
  a JavaScript bot check to scripts even with browser headers, so it needs a browser download. The PTSF map PDF has no table.
- **Mississippi**: the MSDH trauma pages and https://msdh.ms.gov/msdhsite/index.cfm/49,2739,325,pdf/Trauma_Centers.pdf now
  return 404/500 (site restructured). A Wayback copy dated 2025-11-02 exists, but the archive returned errors on download.
- **Colorado**: the only CDPHE trauma layer
  (https://www.cohealthmaps.dphe.state.co.us/arcgis/rest/services/OPEN_DATA/cdphe_trauma_center_designation/MapServer/0)
  holds data from 2018, which is too old.
- **Oklahoma**: no statewide official list found online. Only Oklahoma City/Tulsa EMS protocol tables exist, and they are not state data.
- **Alaska**: the DOH page lists no facilities. **West Virginia**: only the ACS state chapter's page, which is not official.
- **Missouri** TCD report PDF (Dec 2024) gives counts only, not a list.

Lists published with contact names, phone numbers or emails were stored without those columns (MN, KS, NE).

## Matching
`apply_trauma.py` matches each list entry to bundle rows by normalized name (brands, renames, generic words handled),
city/ZIP/county, street address, and coordinates (ACS gives coordinates; ≤300 m plus a name check). Ties are left
**ambiguous** (no level). Licensing duplicates on one campus (same name or street number) share the match; psychiatric
/ long-term-care duplicates of an acute row don't get it. `aliases.json` holds hand-verified matches (each with a
reason) and three type fixes (Childress Regional, TX and Sacred Heart, Spokane were typed CHILDREN in HIFLD;
AdventHealth Ottawa, KS was typed LONG TERM CARE). A list that names one hospital twice, once for the adult level and once
for its children's service (e.g. Hennepin, OHSU/Doernbecher), gives that row both levels.
Facilities missing from the bundle are added from HIFLD (open rows) or, failing that, from the ACS record (`add`).

## Run
    tools/trauma/fetch_trauma_sources.sh        # optional refresh
    python3 tools/trauma/apply_trauma.py         # rewrites Resources/Data/hospitals.json + dataset_meta.json
    python3 tools/trauma/test_trauma_data.py
    sh tools/linux-harness/run_build41.sh

It is idempotent and also runs at the end of `tools/build_dataset.py`. Reports: `report/diff.csv` (every change),
`report/source_matching.csv` (every list entry: matched / ambiguous / unmatched), `report/summary.json`.
