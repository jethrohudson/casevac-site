# Air medical directory (build 24)

`airmed.json` (bundled in `EPMedRoute/Resources/Data/`, published to the data repo) is built from
`us-air-ambulance-dispatch.csv`, which holds numbers copied from each operator's own public web page.
**ETHOS and ADAMS are not used and must not be added.**

## Rebuild

1. Download the US Census Gazetteer files (2024 or newer: `2024_Gaz_place_national.txt`,
   `2024_Gaz_cousubs_national.txt`, `2024_Gaz_counties_national.txt`) into one folder.
2. `python3 tools/airmed/build_airmed.py tools/airmed/us-air-ambulance-dispatch.csv <gazetteer dir> EPMedRoute/Resources/Data/airmed.json`
   Rows with the same program and number are merged. Base cities are matched place → county subdivision →
   county (a county match is flagged approximate); a base that matches nothing falls back to the state centre
   (flagged, and never ranked by distance). Unmatched names go to `airmed.json.unresolved.txt`
   (the last run is saved as `unresolved-bases.txt`).
3. Run the logic checks: `tools/linux-harness/run_airmed.sh` (validates the real file).

## Publish (Pages feed in the `casevac-data` repo)

    cp EPMedRoute/Resources/Data/airmed.json <casevac-data>/data/airmed/v1/
    python3 tools/sign_airmed.py <casevac-data>/data/airmed/v1 --key ~/casevac-data-ed25519-private.key \
        --expect-pub gUHkVgPU1IGvjd8J4rYuXA7TNsTBeA/oxo/+tmw9IoY= \
        --previous-manifest https://jethrohudson.github.io/casevac-data/data/airmed/v1/manifest.json
    cd <casevac-data> && git add data/airmed && git commit -m "Air medical directory update (signed)" && git push

`--previous-manifest` bumps `version` only when the file changed (the app refuses a lower version). The private
key never goes in a repo. A bundled file newer than the downloaded one (by `dataDate`) wins after an app update.
