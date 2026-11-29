# Project history and status (as of 29 Nov 2026)

**Confidential (Orennia internal).**

Goal: map overhead **distribution** power lines (the network OpenStreetMap mostly lacks) near farmland, industrial
sites and towns, for wind, solar and data-center screening. The deliverable per area is one lines-only GeoJSON
(every feature a MultiLineString, WGS84) holding distribution lines only.

## 1. Timeline: what was added, and why

| When | Step | What it does | Why |
|---|---|---|---|
| Early Nov | **Nevada pilot** (scripts, before plmap) | Lidar wire detection (`arid` profile), road-side scoring, "Satellite Analysis" lines from the original file, gap fills. NV v1–v5. | First proof that 3DEP lidar shows distribution wires. |
| Early Nov | **De-duplication** | Overlapping road-side / Hough detections reduced to one. | NV v3 overstated new line by 19 %. |
| Early Nov | **Urban rule** | Stricter thresholds in tiles with many buildings. | Carson City false lines (7/12 genuine before). |
| 6 Nov | **PA pilot, 4 counties** | `canopy` isolation profile for wooded states; every tile processed. 60/60 precision. | Nevada's isolation rule let tree canopy through in PA. |
| 6–9 Nov | **plmap package** | Pilot scripts refactored into one configurable, resumable pipeline (`plmap/`). PA batches 1–5 (16 counties). | Repeatable runs. |
| 10 Nov | **Extra lidar sources** | Planetary Computer COPC (Luzerne 2018) and local LAZ folders, used only where the AWS bucket has no survey. | Luzerne and York gaps in the bucket. |
| 12 Nov | **Pole-chain tier** (`lidar_kind = road_side_poles`) | Road sides with pole-height returns at a steady offset count as a line; short isolated chains go to `low_review`. All 17 counties done so far were **re-lined** with it (`relines.sh`). | Some surveys (Lycoming, Greene) return poles and crossarms but almost no wire points. |
| 12 Nov | **Urban pole-chain drop** | With `urban_rule`, pole chains in dense blocks are dropped (mostly streetlights). | Philadelphia, later Allegheny. |
| 12–17 Nov | **Batches 6–7** | Next 5 largest counties; the 4 pilot counties re-run with plmap (replacing the pilot-script output). | Coverage; one method everywhere. |
| 18–19 Nov | **Batch 8** | Potter, Somerset, Crawford, Bedford, McKean. | Coverage. |
| 19 Nov | **Alignment (v16)** | Staggered ~100 m road-side pieces chained and redrawn as one continuous line along the road; OSM duplicates removed; ends snapped. | Each 100 m piece was its own feature at its own offset. |
| 19 Nov | **Parallel circuits, longer joins (v17)** | Off-road dashes in one corridor redrawn as one smoothed line; joins up to 100 m (road) / 120 m (off-road). | Corridors drawn as several zig-zag lines. |
| 19–20 Nov | **Duluth metro v1** | St. Louis + Carlton (MN) and Douglas (WI) inside a bbox, PA v17 method. | Separate request. |
| 20 Nov | **Bridges, one feature per line, side switches (v18)** | Road-corridor bridges (gaps ≤ 400 m, ≤ 800 m with lidar inside); pieces meeting end to end with nothing else touching become one feature; side switches / side-by-side duplicates resolved in rural areas. | Obvious long lines left broken (Blain, Perry Co.). |
| 20 Nov | **Distribution only; transmission as context (NV v9 / PA v18)** | Non-distribution lines leave the deliverable; inside the alignment they only remove lidar lying on them. Satellite lines treated like gap fills (NV). Straight-line (corridor) bridges. | Your review: you delete non-distribution lines anyway; they were blocking joins. |
| 20 Nov | **Poles as gap evidence (NV v10 / PA v19)** | OSM + Mapillary poles let bridges span up to 1.2 km and lift confidence; poles near interstates / on centrelines ignored. Pole-only lines were tested and **rejected**. | More gaps filled where poles confirm the line; Mapillary clusters in highway medians were noise. |
| 21–22 Nov | **Batch 9** | Washington, Berks, Erie, Butler, Franklin (least-forested of the next largest). PA v20–v25. | Coverage. |
| 22–23 Nov | **Batch 10 (part)** | Lebanon, Dauphin, Adams, Mercer, Lawrence. PA v27–v31. Fayette paused half done. | Coverage. |
| 23 Nov | **Review of v31 → 1.2.0, PA v32** | Network snapping and node/edge table; lines cut at the processed edge and labelled by location; unique ids enforced; pole-chain wire cover null; survey, year and utility per line; county checks that fail the release; README figures from the final file. | Business review: fragmented network, label and id errors, York and weak counties unflagged. |
| 23 Nov | **Fayette (v33), 1.2.1** | Fayette finished; Greene now flagged against two processed neighbours and acknowledged. Releases v33-v49 say "plmap 1.2.1". | Coverage. |
| 23-24 Nov | **Batch 10 rest, Blair, Delaware** | Cambria, Blair, Delaware (v34-v36). With Delaware all of PECO's Pennsylvania territory is processed. | Coverage; PECO completeness benchmark. |
| 24-25 Nov | **Batch 11** | Columbia, Northumberland, Snyder, Montour, Union (v37-v41): the least forested remaining counties (WorldCover 2021 tree share). | Coverage, most open land first. |
| 26-27 Nov | **Batch 12** | Armstrong, Clarion, Susquehanna, Juniata, Mifflin (v42-v46). Juniata acknowledged (2017 survey: 96 % pole chains). | Coverage. |
| 26 Nov | **PA_17County_D24 test** | A farmland D24 tile read as local LAZ: no lines in either survey there and no false lines. | Check before downloading 2.9 TB. |
| 27-28 Nov | **Batch 13 (part)** | Jefferson, Fulton, Wyoming (v47-v49); Wayne was in progress. | Coverage; the user asked for all remaining counties. |
| 29 Nov | **Workspace reset; 1.3.0** | The cloud workspace was reset: the 1.2.1 working copy, all county work files and cached Mapillary poles were lost (deliveries were not). Code rebuilt from the 1.2.0 package; `base:` lets releases build on v49; lint clean-up with output unchanged; backups to a company folder after every county. | Recovery; hand-off to the developers. |
| 22 Nov | **Engineering review** | Alignment 2.5–3× faster (identical output); packaging cached per county; shared lidar nodes cached; distribution filter, release, area check image and queue runner moved into the repo; rejected pole-only lines removed from the code. | Hand-off for multi-state scale. |

## 2. Status by area: does every area have every improvement?

The pipeline has three layers. A county has an improvement only if the layer it lives in was (re)run after it was added.

| Layer | Steps | Re-run cost |
|---|---|---|
| A. Tiles | lidar read, wire points, Hough lines | hours per county (network-bound) |
| B. County lines | finalize (road-side scoring, pole-chain tier), dedupe, gap fill | minutes per county |
| C. Package | alignment (chains, bridges, poles, merge, side switch), cross-county joins, distribution filter | seconds–minutes per county; cached |

### Pennsylvania: 57 of 67 counties (v49; see the release README for current totals)
Remaining: Wayne, Huntingdon, Monroe, Warren, Sullivan, Clinton, Pike, Elk, Forest, Cameron (`config/PA/PA_queue.txt`),
all at least 72 % forest. The work files of the 57 counties are gone: they are packaged from the v49 release (`base:`,
RUNBOOK §6b) until they are reprocessed.
| Check | Status |
|---|---|
| Same tile method (A) | **Yes**, all 57. Wire detection (`wires.py`) has not changed since 6 Nov; later reader changes were error handling only (missing octree files) and extra lidar sources. The 4 pilot counties were re-run with plmap in batch 7. |
| Pole-chain tier (B) | **Yes**, all 57: the 17 counties done before 12 Nov were re-lined; later ones ran with it. |
| Urban rule | Philadelphia and Allegheny only (by design). |
| Alignment, bridges, merge, side switch, poles, network, utility (C) | **Yes**, all 57. Alignment is frozen as delivered in v49 for those counties (their work files are gone); cross-county joins, clip, network, utility and checks still re-run at every release. A layer-C code change reaches them only after reprocessing. |
| Mapillary poles | **Partly: 16 of 57** (their poles are in the delivered lines; the cached poles were lost on 29 Nov, so a rerun of these counties would use OSM poles only unless Mapillary is downloaded again) (Beaver, Bucks, Carbon, Chester, Cumberland, Greene, Lancaster, Lehigh, Luzerne, Montgomery, Northampton, Perry, Philadelphia, Schuylkill, Venango, York). The other 24 use OSM poles only; the Mapillary API was too slow for whole counties. This only changes how many long gaps poles can confirm. |
| Lidar coverage gaps | York: 87 % of tiles have no lidar in the AWS bucket (confirmed 23 Nov: 0 points at York city; the 2024 survey PA_17County_D24 is only on the USGS download site, 233 GB for York, 2.9 TB for the 15 counties it covers, RUNBOOK §7). Erie: lidar records poles but almost no wires (66 wire road-side lines vs 3,402 in Crawford, same survey) → mostly `low_review`. |

### Nevada: 7 counties (v10, 6,621 distribution lines)
| Check | Status |
|---|---|
| Tile method (A) and county lines (B) | **No, older.** Nevada's lidar lines come from the pilot scripts (v5), before plmap. They lack the pole-chain tier and later scoring fixes. |
| Alignment, bridges, poles, distribution only (C) | **Yes**: applied to the v5 lines with `tools/legacy/nv_apply_alignment.py` (v6–v10), with 124k Mapillary poles. |
| Coverage | Washoe, Clark, Lyon, Douglas, Storey, Carson City, part of Nye. The other 10 counties were not processed (mostly no public lidar or empty desert). Pahrump (Nye) and north Washoe have no public lidar. |
| To bring Nevada fully up to date | Re-run Nevada end to end with plmap (`wire_profile: arid`, `tile_selection: populated`, frontier on), then decide how to merge the Satellite Analysis lines (`extra_lines`). About 50–100 vCPU-hours. |

### Duluth metro (v1)
| Check | Status |
|---|---|
| Layers A–B | Yes (plmap, PA v17 method). |
| Layer C | **No: v17-era alignment.** No road/corridor bridges, no one-feature-per-line merge, no side switches, no pole evidence, and transmission lines still included. You asked not to update Duluth for now. A re-package with the current code takes minutes (`python -m plmap package` on each state config, then a combine). |

## 3. Decisions on record
- Deliverable = distribution lines only: `power_type` `distribution` (OSM `minor_line` / `cable`) and `distribution (inferred)` (lidar, gap fills).
- Poles are gap evidence only; they never create a line on their own.
- Mapillary is kept as evidence but filtered (interstate/ramp buffer 40 m, centreline 3 m).
- Thermal imagery: not viable for distribution lines (resolution, revisit, no public source). Alternatives reviewed: street-view detection, commercial lidar, utility hosting-capacity maps.
- Satellite / NAIP detectors were tested and dropped (see `RESULTS_AND_VALIDATION.md`).
