#!/usr/bin/env bash
# Re-downloads the official trauma lists into tools/trauma/raw/ (build 41). Then:
#   python3 tools/build_dataset.py   (runs apply_trauma.py at the end), or just
#   python3 tools/trauma/apply_trauma.py
# After a refresh, update the asOf dates in raw/retrieved.json by reading each list's own "as of" line, and check
# for a newer CA / MI / IA / WA posting (their URLs change with each edition).
set -euo pipefail
cd "$(dirname "$0")/raw"
UA="Mozilla/5.0 (casevac trauma audit)"
get() { curl -sSL --fail -A "$UA" -o "$1" "$2"; echo "ok $1"; }
# ACS verified trauma centers (national): the facs.org search page's own JSON endpoint, all records in one page
curl -sSL --fail -A "$UA" -H 'Content-Type: application/json' -o acs_verified_trauma_centers.json \
  -d '{"SearchTerm":"","CompanyType":"Trauma","Pediatric":false,"StateCityZip":"","Distance":null,"Page":1,"PageSize":1000}' \
  https://www.facs.org/umbraco/surface/institutionsearchsurface/search && echo "ok acs"
get tx_dshs_trauma_facilities.html "https://www.dshs.texas.gov/dshs-ems-trauma-systems/trauma-system-development/texas-trauma-facilities"
get ca_emsa_trauma_centers.pdf "https://emsa.ca.gov/wp-content/uploads/sites/71/2025/12/California-Designated-ACS-Verified-Trauma-Centers-12.02.25.pdf"
get fl_doh_designated_trauma_centers.json "https://services1.arcgis.com/CY1LXxl9zlJeBuRZ/arcgis/rest/services/Florida_Designated_Trauma_Centers/FeatureServer/0/query?where=1%3D1&outFields=*&f=json"
get ny_doh_trauma_centers.html "https://www.health.ny.gov/professionals/ems/state_trauma/trauma2.htm"
get ia_hhs_verified_trauma_centers.pdf "https://hhs.iowa.gov/media/10943/download?inline="
get wa_doh_trauma_designated_services.pdf "https://www.doh.wa.gov/sites/default/files/2022-02/530101.pdf"
get mi_mdhhs_designated_trauma_facilities.pdf "https://www.michigan.gov/mdhhs/-/media/Project/Websites/mdhhs/Trauma/Designation/Designation-List/List-of-Designated-Trauma-Facilities-9126.pdf"
get al_adph_trauma_centers.html "https://www.alabamapublichealth.gov/aths/trauma-center-levels.html"
for f in ca_emsa_trauma_centers ia_hhs_verified_trauma_centers wa_doh_trauma_designated_services mi_mdhhs_designated_trauma_facilities; do
  pdftotext -layout "$f.pdf" "$f.txt"
done
# Build 41 phase 1 lists (Dec 5, 2026)
UAB="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
getb() { curl -sSL --fail -A "$UAB" -o "$1" "$2"; echo "ok $1"; }
# MN: the CSV has trauma-program contact names/emails; keep only facility, level, address, RTAC
getb /tmp/mn_trauma.csv "https://www.health.state.mn.us/facilities/traumasystem/documents/trauma_hospital_contacts.csv"
python3 - <<'PY'
import csv
rows = list(csv.reader(open("/tmp/mn_trauma.csv", encoding="cp1252")))
keep = []; hdr = rows[0][:6] + [rows[0][10]]
for r in rows[1:]:
    k = r[:6] + [r[10]]
    if k not in keep: keep.append(k)
w = csv.writer(open("mn_mdh_trauma_hospitals.csv", "w", newline="", encoding="utf-8")); w.writerow(hdr); w.writerows(keep)
print("ok mn_mdh_trauma_hospitals.csv")
PY
getb il_idph_trauma_centers.json "https://idph.illinois.gov/DPHPublicInformation/api/EMS/getEMSTraumaCenters?region="
getb wi_dhs_hospitals_trauma.json "https://uatdhsgis.wi.gov/server/rest/services/Hosted/Wisconsin_Hospitals/FeatureServer/1/query?where=1%3D1&outFields=*&f=json"
getb ks_kdhe_trauma_centers.json "https://services9.arcgis.com/Q6wTdPdCh608iNrJ/arcgis/rest/services/Kansas_Trauma_Centers_(Public)/FeatureServer/1/query?where=1%3D1&outFields=USER_Facility,USER_Designation_Level,USER_Address&f=json"
getb ar_adh_designated_trauma_centers.pdf "https://healthy.arkansas.gov/wp-content/uploads/Designated-Trauma-Centers-10-20-2026.pdf"
getb az_adhs_designated_trauma_centers.pdf "https://www.azdhs.gov/documents/preparedness/emergency-medical-services-trauma-system/trauma/az-designated-trauma-centers.pdf"
getb or_oha_trauma_hospitals.xlsx "https://www.oregon.gov/oha/PH/PROVIDERPARTNERRESOURCES/EMS/Documents/Oregon-Trauma-Hospitals.xlsx"
python3 -c "
import csv, openpyxl
ws = openpyxl.load_workbook('or_oha_trauma_hospitals.xlsx').active
w = csv.writer(open('or_oha_trauma_hospitals.csv', 'w', newline='', encoding='utf-8'))
[w.writerow(['' if c is None else c for c in r[:4]]) for r in ws.iter_rows(values_only=True) if any(c is not None for c in r[:4])]
" && echo "ok or csv (needs python openpyxl)"
getb id_dhw_tse_facility_designations.html "https://healthandwelfare.idaho.gov/providers/idaho-time-sensitive-emergency/idaho-tse-facility-designations"
getb ut_bems_trauma_systems.html "https://ems.utah.gov/operations-and-response/specialty-care-vulnerable-populations/stroke-stemi-trauma-systems/"
getb mo_dhss_hospitals_tcd.json "https://gis.mo.gov/arcgis/rest/services/DHSS/medicalFacility/MapServer/0/query?where=1%3D1&outFields=*&f=json"
# NE: the DHHS PDF (https://dhhs.ne.gov/OEHS%20Program%20Documents/Trauma%20Designated%20Hospitals.pdf) is transcribed by
# hand into ne_dhhs_trauma_designated_hospitals.tsv (level / facility / city); redo that when DHHS posts a new list.
# PA (PTSF) needs a browser download: https://www.ptsf.org/wp-content/uploads/2026/11/List-of-Trauma-Centers.pdf
for f in ar_adh_designated_trauma_centers az_adhs_designated_trauma_centers; do pdftotext -layout "$f.pdf" "$f.txt"; done
echo "done; now update retrieved.json dates"
