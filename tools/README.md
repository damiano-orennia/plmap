# tools/

| Script | Use |
|---|---|
| `run_queue.sh CONFIG QUEUE DONE [WORKERS]` | Single machine: run the counties in QUEUE one after another with `plmap all`, appending finished ones to DONE. Resumable; a `PAUSE` file next to DONE stops it before the next county. Uses `<config dir>/<STATE>_<county>.yaml` when present (per-county overrides). This is how Pennsylvania was run (`config/PA/`). |
| `release.py -c CONFIG --version V [--notes MD] [--images DIR] [--done FILE]` | Package the finished counties (and the counties of a `base:` release, RUNBOOK §6b) and build the delivery zip: GeoJSON (distribution only, unique ids, checked), summary, county-check, network and utility CSVs, README with every figure from the final file (notes use `{{county.metric}}` tokens), check images. Fails on a county check without an acknowledgement note or a missing check image. Notes example: `notes/PA_v49.md`. |
| `compare_releases.py OLD NEW [--county K ...] [--json OUT]` | Compare two releases (zips or folders): features matched on `line_id` (only in one, geometry moved and by how many metres, properties changed), and the summary, county-check and utility CSVs. Exit 1 on any feature difference. Use it to prove a refactor changed nothing, or to see what a change did. |
| `backup.sh REPO RUN OUT.zip [SECRET_FILE]` | Small backup of the code, run configs, queue and done lists, logs, notes, check images and each finished county's lines (not the lidar caches). Refuses to keep a backup that contains the secret. Copy it off the machine after every county (RUNBOOK §8). |
| `audit.py GEOJSON [-c CONFIG --done FILE]` | Measure a delivered file: ids, repeated metric values, county label vs location, connectivity (dangling ends, groups under 1 km), pole-chain shares. The checks of the Nov 2026 review. |
| `network_edges.py GEOJSON EDGES_CSV OUT [--county K]` | Rebuild edge geometry from the network edge table (which stores positions along each line, not geometry). |
| `tnm_laz.py list / download` | List the LAZ tiles of a survey that is only on the USGS TNM site (e.g. PA_17County_D24) for some counties, with sizes; download them where rockyweb can be reached. Then `lidar.local_laz` with `prefer: true` (RUNBOOK §7). |
| `legacy/nv_apply_alignment.py` | How Nevada v6–v10 were produced: the alignment step applied to the Nevada v5 file from the pilot scripts. Not for new work: run new areas end to end with plmap. |

Check images for a release (one per county, required): `python -m plmap view -c CONFIG --bbox LON0 LAT0 LON1 LAT1 --out images/check_<county>_lines.jpg`.
