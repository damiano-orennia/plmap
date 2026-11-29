# Review notes for the development team

## Status
- **Production use so far:** 35 Pennsylvania counties end to end with this package (Nov 2026, single 2-vCPU machine,
  about 5 h per county), Duluth metro (MN/WI), and the alignment step on Nevada's pilot output. See PROJECT_HISTORY.md.
- **Engineering review, 22 Nov 2026:**
  - alignment vectorized and memoized: 2.5–3× faster, output byte-identical on three test counties;
  - `package` caches each county's aligned features and only redoes changed counties;
  - lidar octree nodes shared by many tiles are cached on disk: about 15 % faster per tile in a PA test, same points;
  - the distribution-only filter, the release script, the area check image (`plmap view`) and the county queue
    moved into the repo (they were session scripts with hard-coded paths);
  - rejected code (lines from pole rows alone) removed; tests 21/21 (new: distribution filter, fit offsets, imports);
  - two output fixes: a second cross-county de-duplication after the joins (it was happening by accident in a session
    script), and NaN written as null (strict JSON); combined lines keep their combined `source`;
  - verified: three PA counties byte-identical before/after; Nevada v10 reproduced exactly; PA v26 geometry identical
    to v25; fresh install from `requirements.lock` + smoke test end to end; Docker image builds and passes the tests.
- **Review of PA v31, 23 Nov 2026** (business review, fixes in 1.2.0): county labels by location and lines cut at the
  processed edge; unique ids checked on export; pole-chain wire cover null (new `lidar_pole_cover`); network snapping
  with a node/edge table; utility per line; survey and year per line; county checks that fail the release; README
  figures generated from the final file; check image required per county. York's empty interior was confirmed as a
  lidar gap in the EPT bucket (0 points read at York city from the 2017 survey), not a processing failure.
- **Workspace reset, 29 Nov 2026 (1.3.0):** the machine that ran plmap was reset and lost the 1.2.1 working copy and
  every county's work files. 1.3.0 was rebuilt from the 1.2.0 package and checked against delivered release v49
  (`tools/compare_releases.py`); releases now build on v49 (`base:`). Lessons, now in RUNBOOK §8: keep the code in a
  private git repository and back up the run folder off the machine after every county. Lint configured and clean;
  `shapely.ops.transform` (deprecated) replaced; 30 tests.
- **Suggested first job for the developer:** `pytest`, the smoke config, then one county you know with `qa` and `view`,
  then fan out (RUNBOOK §6a).

## Known limitations
1. **Recall.** Lidar confirms 12–24% (PA) and 42–50% (NV) of mapped OSM distribution length. Causes:
   - Sparse returns on thin conductors, canopy, buried lines, and OSM geometry that is offset or out of date.
   - The output is a strong **lower bound** on the network.
   - The gap fill recovers some of what's missing. Lowering thresholds trades precision quickly.
2. **Survey age.** Surveys date from 2015 to 2024. Newer construction is missed.
3. **Telecom and power can't be told apart by height.** Conductors above 14 m are flagged as possible sub-transmission or transmission.
4. **`line_id` is unique in a file but not stable across runs.** If you need stable ids, key on geometry hashes.
5. **Tiles at county edges are processed by each county.** `package.dedupe_across_counties` removes boundary duplicates in the state file, and `join_across_counties` joins line ends across the boundary.
6. **Pole-chain lines are a weaker class of evidence than wire lines.** They make up most new length in counties whose survey returned few wire points (Lycoming, Greene, Cumberland). Expect some streetlight chains in newer subdivisions. Keep `lidar_kind` in any product so they can be filtered out.
7. **The NV satellite lines and the PA satellite detector are not part of this package.** See RESULTS_AND_VALIDATION for why.
8. **Some surveys record poles but almost no wires** (Erie, Lycoming, Greene in PA). Those counties are mostly pole chains and `low_review`; flag them in release notes (RUNBOOK §5 wire-evidence check).
9. **Alignment relies on TIGER road geometry.** Where TIGER is offset from the real road, redrawn lines inherit the offset (usually a few metres).
10. **Connectivity is partial.** Network snapping joins line ends that stop short of a line (up to 60 m straight ahead),
    but most `low_review` pole chains are single 100 m road pieces with gaps of 50-400 m to the next line, and the
    alignment only bridges such gaps with evidence (lidar inside, poles, both ends standard). Dangling ends are partly
    real (laterals end) and partly unseen spans.
11. **Utility territories are approximate** (EIA-861 based, validated 2018) and overlap; a line takes the smallest
    territory holding its midpoint.

## Suggested engineering work before production
| Priority | Item | Why |
|---|---|---|
| High | **One job per county** (AWS Batch / ECS / k8s) in us-west-2, workdir on EFS or synced to S3 per county; `package` + release as a final per-state job (RUNBOOK §6a). | The tile step is about 99 % of run time and network-bound (about 75 % of each tile is reading lidar); in-region and parallel is the lever. |
| High | **Regression test in CI**: run `config/smoke_test.yaml`, compare feature counts and km by kind with stored values (±5 %). Reference, 22 Nov 2026 (fresh install, 2 workers, 4 min 45 s): 105 raw lidar lines, 710 road sides scored, 4.1 km high-tier + 2.2 km low-review, 29 delivered features. | The unit tests are synthetic; a real-data check catches drift in inputs (Overture, TIGER) and code. |
| High | **Re-run Nevada end to end with plmap** (`arid`, `populated` + frontier), then merge the Satellite Analysis lines via `extra_lines`. | Nevada's lidar lines predate plmap (no pole-chain tier). |
| Medium | Replace pickles with GeoParquet (`lines_*.pkl`, `gapfills.pkl`, `package_cache.pkl`) and write the deliverable as GeoParquet as well as GeoJSON. | Pickles tie the files to Python/pandas versions; the 35-county GeoJSON is about 200 MB. |
| Medium | Store tile outputs as one Parquet per county (or in S3) instead of many small npz/json files. | Pennsylvania alone is about 330,000 file pairs. |
| Medium | Parallelize `package` across counties (process pool; counties are independent until the cross-county step). | Cold package of 35 counties about 15 min single-threaded. |
| High | **Code in a private git repository with CI** (`pytest`, `ruff`, the smoke-test regression below) and the run folder backed up after every county (`tools/backup.sh`). | The 29 Nov reset lost the only working copy of 1.2.1. |
| Medium | Reprocess the 57 v49 counties with the current code when convenient, so every layer-C change reaches them (today they are packaged from v49 as delivered). | Their work files were lost; `base:` freezes their alignment. |
| Medium | Pin the Overture release and check in CI that it still exists. | Old releases are deleted from the bucket after a few months. |
| Medium | Stable `line_id` (hash of county + rounded geometry). | Ids are unique since 1.2.0 but change every run; downstream joins break. |
| Medium | Mapillary: bulk download (vector tiles) instead of the per-bbox API, so every county gets the same pole evidence. | Only 16 of 35 PA counties have Mapillary poles; the API was too slow. |
| High | **Reprocess with PA_17County_D24** (2024-25 leaf-off): York first, then Lycoming, Cumberland, Adams, Franklin; partial in Dauphin, Lebanon, Berks, Bucks. About 2.9 TB of LAZ over 15 counties (RUNBOOK §7); needs a machine that can download from rockyweb. | York's interior has no lidar in the EPT bucket; pole chains are 75 % of PA features and the 2016-19 surveys caught few wire returns in these counties. |
| High | **Use vendor wire classes**: if D24 (or any survey) has ASPRS class 14 (wire conductor) / 15 (tower), take class 14 points as wire points in `wires.py`. | Direct wire evidence where the vendor classified it; not checked yet (no D24 file read). |
| Medium | **Philadelphia streetlight poles** (OpenDataPhilly) as negative evidence. | Philadelphia has no pole chains today (urban rule drops them), so this only matters once pole chains are allowed there. |
| Medium | **Street-view confirmation of pole chains** (e.g. Wang, Majumdar and Rajagopal, Nature Communications 2023: over 80 % precision/recall in California). | Pole chains are 8-10 of 12 genuine; confirmation would let most move to standard. |
| Low | Erie shoreline: re-run with the 2025 Lake Erie lidar (about QL0) when USGS publishes it. | Erie's 2019 survey caught poles but almost no wires. |
| Low | A per-tile "no lidar" layer in the deliverable. | Shows where an absent line means no data (York, open water). `check_<county>_coverage.png` covers flagged counties. |
| Low | Newer building footprints (Overture / Microsoft 2025). | Building mask and coverage metric. |
| Low | `wire_profile` auto-selection from WorldCover tree share. | Avoids a manual canopy/arid choice per state. |

## Open decisions for the business
- **`all` or `populated` tile selection per state.** `all` costs 3–10× more compute for a few percent more line in eastern states. In empty western states the difference is large.
- **Whether to include `low_review` features in screening products, or keep them for analyst review only.**
- **Whether to buy commercial 15–30 cm imagery** for areas without lidar. Publicly available NAIP at 0.6 m did not work.

## Security
- **One secret only:** `MAPILLARY_TOKEN`, from the environment. It's never logged or written; keep it in Secrets Manager.
- **No customer or personal data** is processed. All other inputs are public datasets (see DATA_SOURCES).
- **Outbound access needed:**
  - `s3-us-west-2.amazonaws.com` and `overturemaps-us-west-2.s3.us-west-2.amazonaws.com`.
  - `raw.githubusercontent.com`.
  - `www2.census.gov` and `tigerweb.geo.census.gov`.
  - `planetarycomputer.microsoft.com`, plus its Azure blob storage.
  - `graph.mapillary.com`.
