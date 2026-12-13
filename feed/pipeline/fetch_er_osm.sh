#!/bin/sh
# Build 37: OSM ER pull around every OSM hospital (450 m), 5x5-degree tiles, one request at a time (public Overpass mirror; be polite). Usage: sh tools/fetch_er_osm.sh [OUT_DIR]; then tools/build_er_entrances.py
OUT="${1:-tools/raw/er_osm}"; mkdir -p "$OUT"; cd "$OUT"
tiles=""
for la in 25 30 35 40 45; do for lo in -125 -120 -115 -110 -105 -100 -95 -90 -85 -80 -75 -70; do tiles="$tiles $la,$lo,$((la+5)),$((lo+5))"; done; done
tiles="$tiles 18,-161,23,-154 50,-170,72,-129 17,-68,19,-64 13,144,16,146"
for bb in $tiles; do
  f=er3_$(echo $bb | tr ',' '_').json
  [ -s "$f" ] && grep -q '"elements"' "$f" && continue
  q="[out:json][timeout:240];nwr[\"amenity\"=\"hospital\"]($bb)->.h;(nwr(around.h:450)[\"name\"~\"emergency|ambulance|trauma|^ER\$|^ED\$\",i];node(around.h:450)[\"entrance\"][\"emergency\"=\"yes\"];nwr(around.h:450)[\"healthcare\"=\"emergency_ward\"];nwr(around.h:450)[\"emergency\"=\"emergency_ward_entrance\"];nwr(around.h:450)[\"emergency_ward\"];);out center tags;"
  for try in 1 2 3; do
    code=$(curl -s -m 300 -w "%{http_code}" --data-urlencode "data=$q" https://maps.mail.ru/osm/tools/overpass/api/interpreter -o $f)
    echo "$bb try$try $code $(wc -c < $f 2>/dev/null)"
    [ "$code" = "200" ] && grep -q '"elements"' $f && break
    sleep 20
  done
done
echo DONE
