# plmap: distribution power lines from public lidar

**Confidential (Orennia internal): contains source code.**

`plmap` maps overhead **distribution** power lines (the 4–35 kV network on wooden poles that OpenStreetMap mostly
lacks) from free USGS 3DEP lidar, closes gaps where a line clearly continues, and writes one lines-only GeoJSON per
state for wind, solar and data-center screening. Every feature is a MultiLineString in WGS84; the deliverable holds
distribution lines only.

**Status (29 Nov 2026):** Pennsylvania 57 of 67 counties (release v49 and its 1.3.0 rebuild), Nevada 7 counties
(v10), Duluth metro (v1). Version 1.3.0 was rebuilt from the 1.2.0 package after a workspace reset, adds building on an
earlier release (`base:`), config inheritance (`extends:`), release comparison and backup tools, and a lint-clean code
base (CHANGELOG). What each area has, and what is still to do: [`docs/PROJECT_HISTORY.md`](docs/PROJECT_HISTORY.md).

## Quick start
```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt && pip install -e ".[dev]"
pytest -q                                         # offline unit tests, a few seconds
ruff check plmap tools tests                      # lint (settings in pyproject.toml)
python -m plmap all -c config/smoke_test.yaml     # 36 tiles near Murrysville PA, about 5 min on 2 cores
python -m plmap view -c config/smoke_test.yaml --bbox -79.685 40.452 -79.650 40.478   # check image over NAIP
```
A real state: copy `config/example_PA.yaml`, set `state`, `state_fips`, `counties`, then follow
[`docs/RUNBOOK.md`](docs/RUNBOOK.md) (one machine: `tools/run_queue.sh`; many machines: one job per county, §6a).

## Pipeline
```
 per tile (600 m, parallel)        per county (minutes)                         per state (package)
 ------------------------------    ------------------------------------------   ----------------------------------
 plan.py   newest survey per tile  lines.py  finalize: score both sides of      package.py  per county, cached:
 ept.py    stream 3DEP points                every 100 m road piece; wire lines,              align.py (chains, bridges,
 wires.py  height above ground,              pole chains, off-road Hough lines;                poles as evidence, merge,
           isolated linear returns,          score mapped lines                                side switches)
           Hough lines             lines.py  dedupe (+ urban rule)                  across counties: dedupe, joins
 -> tiles/<tx>_<ty>.npz/.json      gapfill.py continuity fills                  distribution-only filter
    (about 99 % of run time)       frontier.py (populated mode only)            network.py  clip to processed counties,
                                                                                            snap ends, node/edge table
                                                                                utility.py  utility per line
                                                                                -> <STATE>_power_lines.geojson
                                                                                checks.py   county checks (release gate)
```
Method, thresholds and the reason for each: [`docs/APPROACH.md`](docs/APPROACH.md).

## Commands (`python -m plmap <command> -c config.yaml [--county NAME ...]`)
| Command | Does |
|---|---|
| `counties` | Print the county keys the config selects (for fanning out jobs). |
| `inputs` | County boundary, TIGER roads, Microsoft buildings, OSM power (Overture), Mapillary poles (optional). |
| `plan` | Choose the lidar survey per tile. |
| `run` | Process planned tiles (the long, parallel, resumable step). |
| `lines` | Finalize + dedupe the county's lidar lines. |
| `gapfill` | Continuity gap fills. |
| `frontier` | Populated mode: queue tiles where lines leave the processed area. |
| `package` | Align every finished county (cached), join across counties, clip, build the network, add utilities; write the state GeoJSON, summary, network and utility CSVs. |
| `qa` | 4×3 grid of random lines or fills over NAIP for a county. |
| `view` | Draw the packaged lines over NAIP for a bbox (`--bbox LON0 LAT0 LON1 LAT1 --out x.jpg`). |
| `all` | inputs → plan → run → lines → (frontier) → gapfill for each county, then package. |

Tools: `tools/run_queue.sh` (single-machine county queue), `tools/release.py` (checks, README + zip for delivery),
`tools/compare_releases.py` (what changed between two releases), `tools/backup.sh` (resumable backup),
`tools/audit.py` (measure a delivered file), `tools/network_edges.py`, `tools/tnm_laz.py` (TNM-only lidar),
`tools/legacy/nv_apply_alignment.py` (how Nevada v6–v10 were made from the pilot output). See `tools/README.md`.

## Documents
| File | Read it for |
|---|---|
| `docs/PROJECT_HISTORY.md` | Timeline of every step and improvement, decisions, and status by area (what has / lacks which improvement). |
| `docs/APPROACH.md` | The method, every threshold and why it is set where it is. |
| `docs/RUNBOOK.md` | Running a state: sizing, cost, scale-out design, monitoring, QA acceptance, release, building on an earlier release, backups and recovery. |
| `docs/OUTPUT_SCHEMA.md` | Fields of the GeoJSON and CSVs, and the working files. |
| `docs/DATA_SOURCES.md` | Every input, how it is accessed, licences and attribution. |
| `docs/RESULTS_AND_VALIDATION.md` | Precision checks and what was tried and dropped (satellite, NAIP CNN, lidar poles). |
| `docs/REVIEW_NOTES.md` | Known limitations and the engineering backlog for production. |

## Repository layout
```
plmap/     config.py (all options + defaults)  cli.py  geo.py
           inputs.py   plan.py   ept.py / copc.py (lidar readers)   tiles.py (parallel runner)   wires.py
           evidence.py lines.py  gapfill.py  frontier.py   align.py   package.py   qa.py (grids, view)
           network.py  utility.py  checks.py
config/    example_PA.yaml  example_NV.yaml  smoke_test.yaml  PA/ (Pennsylvania: run config, release config with the v49
           base, per-county overrides, remaining queue, finished counties)
notes/     release notes used for the PA deliveries (examples for --notes)
tools/     run_queue.sh  release.py  compare_releases.py  backup.sh  audit.py  network_edges.py  tnm_laz.py
           legacy/nv_apply_alignment.py
tests/     offline unit tests on synthetic data
```

## Secrets and data
- One optional secret: `MAPILLARY_TOKEN`, read from the environment, never written to disk or logs. Keep it in your
  secrets manager. Mapillary is off in the Pennsylvania config (too slow for whole counties); OSM poles are always used.
- All other inputs are public and need no credentials. No customer or personal data is processed.
