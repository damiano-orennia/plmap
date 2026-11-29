# Runbook: running a new state

## 1. Pick the machine
- **Where.** Run in **AWS us-west-2** if you can. The 3DEP lidar bucket (`usgs-lidar-public`) and the Overture bucket are both there, so reads are fast and free in-region. On-premises works too, but a large state streams about 1–3 TB of compressed lidar over the internet.
- **CPU.** The tile step is CPU-bound and runs in parallel. Measured throughput on a 2-vCPU machine:

| Landscape | Tiles per vCPU-hour |
|---|---|
| Wooded / eastern (PA, `canopy`) | 300–450 (forest is the slowest) |
| Arid / western (NV, `arid`) | About 600–900 |

- **Memory.** Allow about 2 GB per worker, plus 16 GB headroom for the county finalize step. The largest county (Clark, NV) peaked at about 8 GB.
- **Disk.** Tile outputs are small, about 10–15 MB per 1,000 tiles (Beaver County, PA: 9 MB for 820 tiles), so Pennsylvania in full needs about 5 GB. Keep them: they're what `lines`, `gapfill` and `qa` re-read. The lidar itself is streamed and not stored.

## 2. Estimate the run
Tiles ≈ the state's land area in km² / 0.36. Divide by tiles per vCPU-hour to get vCPU-hours.

| State (all tiles) | Tiles | vCPU-hours | On 64 vCPU |
|---|---|---|---|
| Pennsylvania | about 330k | about 750–1,100 | About 12–17 h, plus finalize |
| Nevada (populated + frontier) | about 30–60k | about 50–100 | About 1–2 h |
| Texas (all) | about 1.9M | about 3,000–6,000 | 2–4 days; consider `populated` mode |

`populated` mode with frontier processes roughly 10–40% of tiles, depending on how built up the state is. In PA's pilot counties, processing all tiles instead of populated ones added only 4% more line.

The finalize, dedupe and gap-fill steps are single-threaded **per county**, at about 5–40 minutes per county. For a state, run several county processes side by side (see §4).

## 3. Configure
```bash
cp config/example_PA.yaml config/OH.yaml     # set state, state_fips, counties: all
```
Choose:
- **`wire_profile`.** `canopy` for wooded states and `arid` for desert and steppe. If unsure, run the smoke test both ways on one county and QA both.
- **`tile_selection`.** `all` if farmland and industrial land between towns matter; `populated` plus `frontier` to save compute in empty states.
- **`urban_rule: true`** if QA shows false lines in dense downtowns.
- **`overture.release`.** Set it to a current release. Old releases are removed from the bucket after a few months.

Then export `MAPILLARY_TOKEN` from your secrets manager. It's optional; without it, pole evidence is OSM only.

## 4. Run (one machine)
```bash
python -m plmap inputs -c config/OH.yaml            # county boundaries, roads, buildings, OSM; about 1-5 min per county
python -m plmap all    -c config/OH.yaml --county franklin --workers 0    # one county: plan, tiles, lines, gap fill, package
sh tools/run_queue.sh config/OH.yaml queue.txt done.txt                  # many counties in turn; resumable; PAUSE file stops it
```
- **Resumable.** Every step can be re-run. Finished tiles are skipped and failed tiles (`"err": true`) retried, so after
  a crash, a timeout or a spot-instance loss just run the same command again.
- **Logs**: `<workdir>/<STATE>/logs/plmap.log`, with tiles/min and an ETA every 50 tiles.
- **Where time goes** (2 vCPU, PA): tiles about 99 % (about 20 tiles/min; about 75 % of each tile is reading lidar over the
  network, 25 % wire detection), finalize 1-3 min, dedupe and gap fill under 1 min, alignment 5-30 s per county.
  So throughput scales with cores and network: run in AWS us-west-2 next to the lidar bucket.
- Octree nodes shared by many tiles are cached under `<workdir>/<STATE>/cache/ept` (`lidar.share_nodes`); expect a few
  GB per large county. Delete it after the county's tiles are done.

## 5. QA and acceptance (per county)
```bash
python -m plmap qa   -c config/OH.yaml --county franklin --what lines --seed 1    # 12 random lidar lines over NAIP
python -m plmap qa   -c config/OH.yaml --county franklin --what fills --seed 1    # 12 random gap fills
python -m plmap view -c config/OH.yaml --bbox -77.69 39.92 -77.63 39.96 --out check_franklin.jpg   # a town, all delivered lines
```
- Grids: yellow = line, red = wire returns. Accept a county at **≥ 11/12 lines** and **≥ 10/12 fills** genuine;
  `--kind road_side_poles` checks pole chains alone (accept at 10/12).
- `view` draws the packaged lines over the latest NAIP with a legend (OSM green, standard yellow, low_review orange,
  road bridge magenta, other fill cyan, side switch white). Use a town and its surrounding farmland.
- **Wire-evidence check.** Compare the county's strong road-side share with its neighbours (from `roadside.parquet`:
  cover ≥ 0.2, contrast ≥ 6, hag ≥ 5) or the count of `kind == "road_side"` in `lines_raw.pkl`. A share under about 1 %
  means the survey returned few wire points (Lycoming, Greene, Erie): most length will come from pole chains and be
  `low_review`. Say so in the release notes.

| Symptom | Fix |
|---|---|
| Lines along forest edges or tree rows | Use `wire_profile: canopy`. |
| Lines along roof edges | Check that the building footprints loaded (`buildings.parquet` has rows). |
| Lines across parking lots or downtown blocks | Set `urban_rule: true` (per-county config, e.g. `OH_columbus.yaml`). |
| Very few lines in a populated county, wire points shown as dots along streets | Survey returned poles but few wires. The pole-chain tier handles it; QA with `--kind road_side_poles`. |
| Pole-chain lines along subdivision streets with underground service | Raise `thresholds.pole_chain.min_run_m` (e.g. 500), or filter `lidar_kind = road_side_poles` there. |
| Fills cutting across lots | Raise `gapfill.weak_cover` / `weak_contrast` to 0.1 / 4. |
| Obvious long line still broken | Check `gap_evidence` of nearby bridges; the limits are in `align.road_bridge` / `corridor_bridge` (APPROACH §8). |

Also check `plan_summary.json`: `tiles_no_lidar` shows how much of the county has no public lidar.

**Automatic county checks (release gate).** `release.py` runs `plmap/checks.py` on the packaged file: share of tiles with
lidar (< 90 % fails), share of built-up 2 km cells reached by a standard line, standard km/km² and building coverage
against the median of the processed neighbouring counties (< 0.4x fails). A county that fails stops the release until it
is fixed or acknowledged with a note in the config; the note and a coverage map (`check_<county>_coverage.png`) go into
the README:
```yaml
checks:
  acknowledged:
    york: "87% of tiles have no lidar in the EPT bucket; needs PA_17County_D24 (RUNBOOK §7)."
```
`python tools/audit.py <geojson> -c config.yaml --done done.txt` measures a delivered file the way the Nov 2026 review
did (IDs, wire cover values, county labels, connectivity, pole-chain shares).

## 6. Package and release
```bash
python -m plmap package -c config/OH.yaml          # all finished counties -> output/OH_power_lines.geojson + summary CSV
python tools/release.py -c config/OH.yaml --version v1 --notes notes/OH_v1.md --images qa_images/ --state-name Ohio
```
- `package` re-aligns only counties whose inputs, code or config changed (`<county>/package_cache.pkl`), then runs the
  cross-county de-duplication and joins and the distribution filter. 35 PA counties: about 30 min cold, a few minutes warm.
- After the joins, `package` clips lines to the processed counties and labels each by location, snaps line ends into a
  network (node/edge CSVs, `network_id`), assigns the utility (HIFLD territories, downloaded once per state) and checks
  that every `line_id` is unique.
- `release.py` checks the file (MultiLineString only, distribution only, unique ids), runs the county checks, requires
  `check_<county>_lines.jpg` for every county, writes a README whose every figure comes from the final file (notes use
  tokens such as `{{lawrence.features}}`; see the script's docstring), adds the images and zips everything to
  `<workdir>/<STATE>/release/`. Any failure exits with status 1 and nothing is zipped.
- Deliver the zip. Mark it Confidential if it includes anything beyond public-data results.

## 6a. Scaling out: many states
Each county is independent until `package`. The recommended layout for a production run:

```
                 +--------------------+     one job per county (AWS Batch / ECS / k8s Job), 16-64 vCPU each,
 state config -> | plmap inputs (once)| --> python -m plmap all -c state.yaml --county <c> --workers 0
                 +--------------------+     workdir on a shared filesystem (EFS / FSx) or synced to S3 per county
                                                         |
                                                         v
                                 python -m plmap package -c state.yaml   (one job per state, 4-16 GB RAM)
                                                         |
                                                         v
                                 tools/release.py -> zip / S3 / data warehouse
```
- **Container**: `Dockerfile` in the repo. Inject `MAPILLARY_TOKEN` from Secrets Manager if Mapillary is enabled.
- **Region**: us-west-2 (lidar bucket and Overture are there; reads are free and fast in-region).
- **Sizing per county job**: 2 GB RAM per worker + 16 GB headroom for finalize; disk 5-10 GB (tiles about 15 MB per 1,000
  tiles, plus the shared-node cache). Use spot instances; the job is resumable.
- **State-level `inputs` first**, once and sequentially: it downloads state-wide files (county list, Overture power) that
  county jobs share.
- **Orchestration**: `python -m plmap counties -c state.yaml` lists the county keys to fan out over. A county is done
  when `<county>/gapfills.pkl` exists; `package` skips unfinished counties with a warning.
- **Per-county overrides** (urban rule, extra lidar sources) go in a per-county config file; keep them in git.
- **Cost guide** (us-west-2 compute-optimized spot, roughly $0.01-0.02 per vCPU-hour in late 2026; check current prices): Pennsylvania all tiles about 750-1,100 vCPU-hours,
  about $10-25 compute; Texas all tiles 3,000-6,000 vCPU-hours. Data transfer in-region is free.
- **Before a new state**: smoke test, then one county end to end with QA, then fan out (§5 acceptance per county).

## 6b. Building on an earlier release (`base:`)
Use this when the per-county work files behind a release are gone (a reset workspace, a lost disk) or were made on
another machine, and you want to add counties without reprocessing the old ones. Put the earlier release's files
somewhere and point a release config at them:
```yaml
# config/PA/PA_release.yaml
extends: PA.yaml                     # every setting of the run config, including checks.acknowledged
base:
  geojson: ./base/PA_v49/PA_power_lines.geojson
  summary: ./base/PA_v49/PA_summary_by_county.csv
  checks:  ./base/PA_v49/PA_county_checks.csv
```
```bash
sh tools/run_queue.sh config/PA/PA.yaml config/PA/PA_queue.txt done.txt      # new counties, as usual
cat config/PA/PA_done_v49.txt done.txt > release_counties.txt
python tools/release.py -c config/PA/PA_release.yaml --version v50 --done release_counties.txt \
       --notes notes/PA_v50.md --images images/ --state-name Pennsylvania
```
- Base counties keep their final features and summary rows from the earlier release; `package` then runs the
  cross-county de-duplication and joins, clip, network, utility and county checks over base and new counties together,
  so lines meeting at a new county's boundary are joined. A county with its own `lines_final.pkl` always wins.
- Lidar tile share and built-up cells of base counties come from the base county-check CSV (their tiles and buildings
  are not on disk); standard density and pole-chain share are recomputed.
- Keep the earlier release's check images (`check_<county>_lines.jpg`, `check_<county>_coverage.png`) in the images
  folder: the release needs one per county.
- Notes: start from the earlier release's notes with `{{county.metric}}` tokens (e.g. `notes/PA_v49.md`), so the figures
  are recomputed from the new file.
- Check what changed: `python tools/compare_releases.py OLD.zip NEW.zip` (features matched on `line_id`; CSVs compared
  per county). Rebuilding v49 from its own base gives the same 212,344 features, geometry and properties; only the network
  grouping (`network_id`, `network_km`) moves slightly when it is recomputed.

## 7. Filling gaps with other lidar copies
`plan_summary.json` reports `tiles_no_lidar` where the AWS EPT bucket has no survey. Two more sources can fill those tiles; they are used **only** for tiles the bucket doesn't cover.

**Microsoft Planetary Computer** (`3dep-lidar-copc`) holds some surveys the bucket lacks, such as Luzerne County PA 2018. Its files are read in pieces over HTTPS, with no download needed:
```yaml
lidar:
  planetary_computer:
    - {match: "PA_LuzerneCounty_2018"}     # substring of the STAC item id
```
To find candidate surveys for an area, search the collection with `pystac_client`. Our Luzerne run processed about 4–5 tiles per minute on 2 vCPUs, because the survey is dense (25 pts/m²).

**Downloaded LAZ files** cover surveys that are only on the USGS TNM download site (rockyweb), such as
`PA_17County_D24` (flown Dec 2024 - Mar 2025, leaf-off, published May 2026). List and fetch the tiles with
`tools/tnm_laz.py` (run the download where rockyweb can be reached; the Claude workspace cannot), then point the config
at the folder:
```yaml
lidar:
  local_laz:
    - {name: "PA_17County_D24", local_dir: /data/laz/PA_17County_D24, prefer: true}
```
Without `prefer` a local source fills only tiles the EPT bucket lacks (York's gap). With `prefer: true` it replaces the
older survey wherever it covers a tile. Each file's CRS and vertical units (feet or metres) are read from its header.
Check one file first: if the vendor classified wires (ASPRS class 14) and towers (15), `wires.py` should take class 14
points as wire points directly (not built yet: no D24 file has been read).

PA_17County_D24 over the 15 processed PA counties, from the TNM API on 23 Nov 2026 (share of the county inside the
listed tiles' bounding boxes):

| County | Tiles | GB | Share covered |
|---|---|---|---|
| York | 2,370 | 233 | 97% |
| Lycoming | 3,372 | 537 | 100% |
| Dauphin | 426 | 43 | 27% |
| Cumberland | 1,462 | 154 | 97% |
| Lebanon | 324 | 35 | 31% |
| Adams | 1,404 | 152 | 99% |
| Franklin | 2,136 | 257 | 100% |
| Berks | 527 | 74 | 22% |
| Schuylkill | 1,559 | 209 | 73% |
| Luzerne | 2,446 | 427 | 99% |
| Allegheny | 2,034 | 260 | 100% |
| Chester | 2,042 | 242 | 98% |
| Montgomery | 1,131 | 138 | 84% |
| Bucks | 747 | 98 | 44% |
| Philadelphia | 443 | 62 | 100% |
| **Total** | **22,423** | **2,919** | |

Dauphin, Lebanon, Berks and Bucks are only partly covered in what the API lists today (more blocks may still be
published). Lidar processing reads whole LAZ files, so budget disk for the files plus about 2x the per-tile reading time
of EPT.

After adding a source, re-run `plan`, `run`, `lines` and `gapfill` for the county. Tiles already done are skipped, so
for a `prefer` source move the county's `tiles/` folder aside first (or the old survey's tiles are kept).

## 8. Backups and recovery
The machine that runs plmap holds hours to weeks of work (tiles, county lines, caches) that a reset or a lost spot
instance deletes. Keep a copy elsewhere after every county:
```bash
sh tools/backup.sh . /path/to/run_dir backups/plmap_backup_$(date +%Y%m%d_%H%M)_CONFIDENTIAL.zip secrets/mly
```
It holds the repository, the run configs, queue and done lists, logs, release notes, check images and each finished
county's packaged lines (`snap_<county>.geojson`); not the rebuildable lidar caches. Copy it and each release zip to two
places that do not share the machine's fate (for example a company file share and a private git repository; never a
public one: the code is Confidential). Commit code changes to git as you make them.

To recover: unzip the latest backup, install (Quick start), put the latest release under `base/` and continue the
queue; release with `base:` (section 6b). A county that was in progress restarts from its first tile.
