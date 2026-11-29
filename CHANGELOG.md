# Changelog

## 1.3.0 (29 Nov 2026): rebuilt after a workspace reset; build on an earlier release; clean-up
**What happened.** On 28-29 Nov 2026 the cloud workspace that ran plmap was reset. The 1.2.1 working copy, every
county's work files (tiles, lines, package caches) and the cached Mapillary poles were lost. Delivered releases were not
affected. This version was rebuilt from the 1.2.0 hand-off package (23 Nov) and checked against the last delivery, PA
v49 (57 counties); see "Checks" below and docs/PROJECT_HISTORY.md.

- **1.2.1 changes.** PA v33-v49 were made with 1.2.1. Its own changes were not in any package that survived, and
  the session record that would list them only reaches back to 27 Nov. What is known: release notes, county-check notes and
  the queue snapshot step (all restored below). README template, summary, county-check, network and utility outputs
  of a rebuild from this code match v49's layout field for field (`tools/compare_releases.py`).
- **Build on an earlier release** (`base:` in the config; `package.base_counties`). When the per-county work files of
  a release are gone, its final features, summary rows and county-check rows stand in for those counties; new
  counties are processed as usual and packaged with them. Base features are final as delivered: the cross-county
  de-duplication, joins, clip, network snapping and utility assignment only relate new features to them (`frozen`
  line ids in `package`, `network.build`, `network.clip_to_counties`, `utility.assign`); network groups are recomputed
  over all lines. A county with its own `lines_final.pkl` always wins. RUNBOOK section 6b.
- **Config inheritance**: `extends: other.yaml` merges a config over another one (`config/PA/PA_release.yaml` extends
  `PA.yaml`), so settings such as `checks.acknowledged` live in one file.
- **County checks** use the base release's lidar tile share and built-up cells for base counties (their tiles and
  buildings are not on disk); density and pole-chain share are recomputed from the final features.
- **Config**: `checks.acknowledged` restored for Greene (flagged from v33) and Juniata (v45). `config/PA/` holds the
  Pennsylvania configs, the release config with the v49 base, the remaining queue and the list of finished counties.
- **New tools**: `tools/compare_releases.py` (feature-by-feature and CSV comparison of two releases; exit 1 on any
  difference) and `tools/backup.sh` (small backup of code, configs, queue state and new county outputs).
- **Clean-up, no change in output**: lint configuration (`ruff`, in `pyproject.toml`) with every finding fixed: unused
  imports, import order, ambiguous names (`l`, `O`, `I`), unused loop variables, NaN tests written as `pd.isna` /
  `np.isnan`, a loop-variable closure in `release.py`, exceptions that were silently swallowed now logged at debug
  level, quadratic list building in the Mapillary download. `shapely.ops.transform` (deprecated in shapely 2.2) replaced
  by `plmap.geo.transform` (same call, vectorized; identical coordinates). Test warnings 38 -> 1 (a third-party
  pydantic warning). Tests 27 -> 31 (base release, frozen network, config inheritance).
- **Checks** (29 Nov 2026):
  - *Line method unchanged*: Montour reprocessed from its first tile with the rebuilt code: 734 lines against 744 in
    v49; 99.6 % of v49's Montour km lies within 5 m of the new lines and 99.7 % the other way; road bridges 190 / 189,
    straight-line bridges 56 / 56, side switches 5 / 5, duplicates dropped 5 / 5. Every difference lies within 700 m of
    the county edge, where v49 joined Montour to its processed neighbours and this single-county test could not.
  - *Clean-up changed nothing*: Montour's lines, gap fills and package re-run with the cleaned code give a
    byte-identical GeoJSON and network CSVs.
  - *Base release*: v49 rebuilt from itself (release v50): the same 212,344 features with identical geometry and
    properties; the network grouping, recomputed, moved slightly (`network_id` renumbered, `network_km` changed for
    7,738 lines, 14 more nodes of 430,245, per-county km in groups of 1 km+ within 1.2 points). County-check and
    utility CSVs identical.
  - *Fresh install*: from the hand-off zip in a new virtual environment, tests pass and the smoke test gives 105 raw
    lidar lines, 710 road sides and 29 delivered features, as in the 22 Nov reference.
- Version 1.3.0.

## 1.2.0 (23 Nov 2026): fixes from the PA v31 review
Line detection is unchanged; the changes are in packaging, checks and release.
- **Network step** (`network.py`): line ends are snapped onto the line they meet (5 m any direction; 25 m within 60°
  of the line's direction; 60 m within 30° between standard lines) and lines are split at junctions into
  `<STATE>_network_nodes.csv` / `<STATE>_network_edges.csv`. Features get `network_id` and `network_km`; the summary CSV
  gets dangling-end share and km in groups of 1 km+ per county. `tools/network_edges.py` rebuilds edge geometry.
- **Clip and label by location**: lines are cut at the edge of the processed counties and `county` is the processed
  county holding most of the line (`output.clip_to_processed`). Pieces under 5 m are dropped.
- **IDs**: straight-line bridges (`-CB-`), side switches (`-SS-`) and other align-made fills get ids; pieces of a line
  split during alignment get `-2`, `-3`; `package.validate_ids` fails the build on a missing or repeated id.
- **`lidar_wire_cover` is null for pole chains**; their 30 m pole-bin share moves to the new `lidar_pole_cover`.
- **`lidar_survey` / `lidar_year`** per lidar-derived feature (survey of the tile at the line's midpoint).
- **`utility` / `utility_type`** per line from HIFLD Electric Retail Service Territories (PNNL copy; `utility.py`),
  and `<STATE>_km_by_utility.csv`.
- **County checks** (`checks.py`): lidar tile share, built-up cells reached, standard density and building coverage
  against neighbours. `release.py` fails on an unacknowledged failure, on a county without `check_<county>_lines.jpg`,
  and on an unknown notes token; README figures (including county notes, via `{{county.metric}}` tokens) come from the
  final file. Acknowledged counties get a coverage map (`check_<county>_coverage.png`).
- **Preferred local LAZ** (`local_laz: [{..., prefer: true}]`): a downloaded survey replaces older EPT surveys wherever
  it covers a tile. `tools/tnm_laz.py` lists and downloads TNM LAZ tiles (e.g. PA_17County_D24).
- `tools/audit.py`: the review's measurements on any delivered file.

## 1.1.1 (23 Nov 2026)
- **Fixed `view` running out of memory on state borders.** Newer NAIP is 0.3 m; a view over Sharon (Mercer Co., PA)
  read a whole Ohio tile at full resolution (several GB). NAIP is now read at no finer than half the output pixel, and
  up to 12 tiles (newest first) are used until the view is filled, so border views no longer have blank strips.

## 1.1.0 (22 Nov 2026): hand-off release
Output of the method is unchanged: on Perry, Greene and Washington (PA) the packaged features are identical to 1.0.x.

- **Faster alignment (2.5–3×).** `align._fit` is vectorized with shapely 2 array functions and memoized per county; road
  axes are built once per county; the straight-line bridge runs its expensive pole count last; pole lookups use
  `dwithin` queries.
- **Package cache.** `package` stores each county's aligned features in `<county>/package_cache.pkl`, keyed on the
  county's input files, the code of `align.py` / `inputs.py` / `lines.py` and the align / threshold config. Adding one
  county to a state no longer re-aligns all the others.
- **Shared lidar nodes cached.** Octree nodes wider than 2 tiles (`lidar.share_nodes`) are cached on disk; about 15 %
  faster per tile in a PA test, same points. Cache writes are atomic (several worker processes share the cache).
- **Distribution only, in the package.** `output.distribution_only` (default true) replaces the filter that lived in a
  session script; `package.is_distribution` defines it. The summary CSV gains km by kind from the delivered features.
- **New command `view`**: packaged lines over NAIP for a bbox, with a legend.
- **Tools in the repo**: `tools/run_queue.sh`, `tools/release.py`, `tools/legacy/nv_apply_alignment.py`; the configs
  used for Pennsylvania in `config/PA/`; release notes examples in `notes/`; `requirements.lock`.
- **Removed**: `align.pole_chain_lines` (lines drawn from pole rows alone; tested and rejected in Nov 2026).
- **Fixed**: NaN property values are written as null (strict JSON); cross-county de-duplication runs again after the
  boundary joins; combined lines keep their combined `source` label; a NumPy warning in `gapfill` (behaviour unchanged).
- **Docker**: builds and passes the tests (adds `libexpat1` for rasterio; code on PYTHONPATH, no build step).
- **Docs**: PROJECT_HISTORY (timeline and status by area), APPROACH §8–9 rewritten for the current alignment, RUNBOOK
  scale-out design, OUTPUT_SCHEMA new classes and columns, REVIEW_NOTES backlog.

## 1.0.x (6–21 Nov 2026)
Pipeline refactored from the pilot scripts; pole-chain tier (12 Nov); urban pole-chain drop; extra lidar sources
(Planetary Computer, local LAZ); alignment (19 Nov), parallel circuits, road and straight-line bridges, one feature per
line, side switches (20 Nov); transmission as context; poles as gap evidence with highway/median filter (20 Nov).
Details per step: docs/PROJECT_HISTORY.md.
