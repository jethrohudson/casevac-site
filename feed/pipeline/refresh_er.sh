#!/usr/bin/env bash
# Weekly: re-pull OSM ER entrances around every OSM hospital (fetch_er_osm.sh, ~60 polite Overpass requests) and rebuild
# er_entrances.json against the hospitals just built. Writes $1 only if the result looks sane; otherwise writes nothing and
# the feed carries the previous er_entrances.json forward. Usage: refresh_er.sh BUILT_DIR OUT_FILE PREVIOUS_ER_FILE
set -uo pipefail
cd "$(dirname "$0")"
BUILT="$1"; OUT="$2"; PREV="$3"
rm -rf raw/er_osm; mkdir -p raw/er_osm
sh fetch_er_osm.sh raw/er_osm | tail -n 20
N=$(ls raw/er_osm/er3_*.json 2>/dev/null | wc -l)
echo "tiles fetched: $N"
[ "$N" -ge 60 ] || { echo "ER refresh: only $N tiles, keeping previous er_entrances.json"; exit 0; }
EP_HOSPITALS="$BUILT/hospitals.json" python3 build_er_entrances.py "$OUT.tmp" "$(date +%F)" --website er_entrances_website.json raw/er_osm/er3_*.json | tail -n 15
python3 - "$OUT.tmp" "$PREV" "$OUT" <<'PY'
import json, os, sys
new, prev, out = sys.argv[1:4]
n = json.load(open(new)); p = json.load(open(prev))
a, b = len(n["e"]), len(p["e"])
print(f"ER refresh: {a} entrances (previous {b})")
if b and abs(a - b) / b <= 0.10: os.replace(new, out); print("ER refresh accepted")
else: os.remove(new); print("ER refresh rejected (count moved more than 10%); keeping previous")
PY
exit 0
