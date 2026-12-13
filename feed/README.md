# CASEVAC reference-data feed

Signed, hourly-checked reference data for the CASEVAC apps, served by GitHub Pages at **https://casevac.app/data/v1/**.

| File | What it is | Source / how often it really changes |
|---|---|---|
| `hospitals.json` | emergency-capable hospitals, trauma levels, stroke certification, ER flags | CMS Hospital General Information (CMS posts new data roughly monthly-quarterly), archived HIFLD (frozen since Aug 2025), OSM ER entrances, CDC stroke (static 2022), state trauma lists + ACS (change a few times a year each) |
| `heliports.json` | every FAA-registered heliport (LZs) | FAA NASR, a new cycle every **28 days** |
| `er_entrances.json` | ER entrance pins | OSM, re-pulled weekly (Sunday 06:17 UTC) + hospital-website entries (manual) |
| `airmed.json` | air-ambulance dispatch numbers | **Manual**: copied from each operator's own web page on the verified date; the feed carries it forward and cannot refresh it |
| `dataset_meta.json` | sources, licenses, coverage counts | rebuilt with the data |
| `manifest.json` + `manifest.json.sig` | `{version, generated_at, sources{name:{as_of,url}}, files[{name,sha256,bytes}]}` and a raw Ed25519 signature (base64) over the exact manifest bytes | public key: `PUBLIC_KEY.txt` (base64 of the raw 32 bytes) |

Every file has exactly the schema of the file bundled in the app (`schema.json` is derived from the bundled files; the feed refuses to publish anything that doesn't match).

## How it runs
`.github/workflows/casevac-feed.yml` (a copy is kept in `feed/workflow/`): hourly at :17 and on demand. It fetches the public sources
(`pipeline/fetch_sources.sh`), refreshes the machine-readable state trauma lists (`pipeline/refresh_trauma.py`), rebuilds
(`pipeline/build_dataset.py`, which applies trauma levels), then `build_feed.py` validates and publishes:

* schema + types per field vs the bundled files, coordinate sanity, unique ids, minimum rows
* record counts within +-10 % of the previous publish (per file), at most 10 % of hospital ids gone, at most 5 % of hospitals moving > 1 km
* if anything fails: **nothing is written or committed**
* if the content of no data file changed: nothing is committed (the manifest is only re-issued, with version + 1, when data changed)
* otherwise version + 1, new manifest, signed with the repo secret `CASEVAC_FEED_SIGNING_KEY` (base64 of the 32-byte Ed25519 seed; never in the repo), self-verified, committed.

Verify a published feed: `python3 feed/verify_feed.py https://casevac.app/data/v1 "$(cat feed/PUBLIC_KEY.txt)"`.

## Not refreshed automatically (honest list)
Trauma lists that are PDFs / HTML pages or need a browser (TX CA NY IA WA MI AL AR NE AZ OR ID UT, PA is not used) are committed snapshots in
`pipeline/trauma/raw/`; update them with `pipeline/trauma/fetch_trauma_sources.sh` and read each list's own as-of date into `retrieved.json`.
ACS, FL, IL, WI, KS, MO and MN are re-downloaded hourly; when one changes, its as-of date becomes the date the change was detected.
Pipeline scripts are copies of the CASEVAC app repo's `tools/` (build 44) with feed-specific fetch/refresh wrappers.
