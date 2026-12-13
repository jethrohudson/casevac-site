#!/usr/bin/env bash
# Feed version of tools/fetch_sources.sh: downloads every raw source into ./raw/ (retries, mirror fallbacks).
# Any failure exits non-zero, so the workflow stops and publishes nothing.
set -euo pipefail
cd "$(dirname "$0")"; mkdir -p raw
UA="casevac-feed/1.0 (+https://casevac.app; support@casevac.app)"
# data.cms.gov's CDN answers 403 to some browser-style user agents; a plain curl-style UA works.
UACMS="curl/8.5.0 casevac-feed"

retry() { local n=0; until "$@"; do n=$((n+1)); [ $n -ge 4 ] && return 1; echo "  retry $n: $*" >&2; sleep $((n*15)); done; }

echo "1/5 HIFLD Hospitals (archived HIFLD Open layer, public ArcGIS mirror; frozen since 2025-08-26)"
retry python3 fetch_hifld.py

echo "2/5 CMS Hospital General Information (data.cms.gov, dataset xubh-q36u)"
retry curl -sSL --fail -A "$UACMS" -o raw/cms_hgi_meta.json \
  "https://data.cms.gov/provider-data/api/1/metastore/schemas/dataset/items/xubh-q36u"
cms_get() { curl -sSL --fail -m 180 -A "$UACMS" -o raw/cms_hgi.csv "$1" && head -c 200 raw/cms_hgi.csv | grep -q "Facility ID"; }
retry cms_get "https://data.cms.gov/provider-data/api/1/datastore/query/xubh-q36u/0/download?format=csv" \
  || retry cms_get "$(python3 -c "import json;print(json.load(open('raw/cms_hgi_meta.json'))['distribution'][0]['downloadURL'])")"

echo "3/5 FAA NASR 28-day subscription, airport/heliport CSV (current cycle; falls back one cycle if not posted)"
CYCLES="$(python3 - <<'PY'
import datetime as d
base=d.date(2025,1,23); today=d.date.today()
n=(today-base).days//28
for k in (n, n-1):
    print((base+d.timedelta(days=28*k)).strftime("%d_%b_%Y"))
PY
)"
CYCLE=""
for C in ${NASR_CYCLE:-$CYCLES}; do
  echo "   trying cycle $C"
  if curl -sSL --fail -m 240 -A "$UA" -o raw/apt.zip "https://nfdc.faa.gov/webContent/28DaySub/extra/${C}_APT_CSV.zip" && unzip -tq raw/apt.zip >/dev/null 2>&1; then CYCLE="$C"; break; fi
done
[ -n "$CYCLE" ] || { echo "FAA NASR download failed" >&2; exit 1; }
rm -rf raw/apt && unzip -q -o raw/apt.zip -d raw/apt
echo "$CYCLE" > raw/nasr_cycle.txt
echo "   cycle $CYCLE"

echo "4/5 OpenStreetMap emergency-ward entrances (Overpass API, US bbox)"
cat > raw/overpass_er.txt <<'Q'
[out:json][timeout:300];
(node["emergency"="emergency_ward_entrance"](17.5,-180,72,-64);
 node["entrance"="emergency"](17.5,-180,72,-64););
out body;
Q
overpass() {
  for EP in https://overpass-api.de/api/interpreter https://maps.mail.ru/osm/tools/overpass/api/interpreter https://overpass.kumi.systems/api/interpreter; do
    echo "   $EP" >&2
    if curl -sS -m 330 -A "$UA" -H "Accept: application/json" --data-urlencode "data@raw/overpass_er.txt" -o raw/osm_er_entrances.json "$EP" \
       && python3 -c "import json,sys; d=json.load(open('raw/osm_er_entrances.json')); sys.exit(0 if len(d.get('elements',[]))>500 else 1)"; then return 0; fi
  done; return 1
}
retry overpass

echo "5/5 Stroke centers by certification (CDC Atlas of Heart Disease and Stroke, layers 11-14; static 2022 data)"
mkdir -p raw/stroke
for L in 11 12 13 14; do
  retry curl -sSL --fail -m 120 -A "$UA" -o "raw/stroke/cdc_$L.json" \
    "https://onemap.cdc.gov/onemapservices/rest/services/NCCDPHP/CDC_hospitals/MapServer/$L/query?where=1%3D1&outFields=*&returnGeometry=false&resultRecordCount=2000&f=json"
  python3 -c "import json;d=json.load(open('raw/stroke/cdc_$L.json'));assert d['features']"
done
date +%F > raw/stroke/retrieved_date.txt
date +%F > raw/retrieved_date.txt
echo "Done."
