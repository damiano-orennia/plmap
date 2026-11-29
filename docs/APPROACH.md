# Approach

## 1. Why lidar
Distribution lines (4–35 kV, on wooden poles along roads and field edges) are the network that matters for interconnection screening. OpenStreetMap maps very little of it. In the PA pilot counties it held 146 km of distribution, while lidar found more than 1,500 km.

3DEP lidar records the conductors themselves as a few returns hanging 5–15 m above the ground in open air. Nothing else in the landscape looks like that. Satellite and aerial imagery at 0.6 m can't reliably show which side of a road a line is on (see `RESULTS_AND_VALIDATION.md`).

## 2. Tiles and survey choice (`plan.py`)
- **Projection.** Each county is processed in its own UTM zone, picked from the county centroid. Tiles are 600 m × 600 m.
- **Survey choice.**
  - The candidate surveys are the 3DEP EPT datasets whose footprint (from the USGS/Hobu index `resources.geojson`) intersects the county. They are ranked newest year first.
  - Coverage is mapped on a 50 m grid from each survey's `ept-sources/list.json`, or from its octree when that file is missing.
  - A tile gets the newest survey covering at least 70% of it. Failing that, it gets the survey with the best coverage, if that is at least 30%.
- **`tile_selection`.**
  - `all`: every tile in the county. Use this when farmland and industrial land matter; PA was run this way.
  - `populated`: only tiles with a building or a mapped line. Add `frontier` to follow lines outward. NV was run this way because most of each county is empty desert.

## 3. Wire points (`wires.py`, per tile)
1. **Height above ground (HAG).** A 1 m ground model is built from class-2 points, with holes filled by the nearest value and a 3×3 smoothing.
2. **Isolation.** Candidates are elevated non-ground returns that are isolated:
   - **`canopy` profile (PA).** The return must be more than 5 m above ground. Within 3 m it may have at most 10 other returns higher than 2 m, and within 1.5 m at most 3 low returns (0.3–3.5 m). The Nevada rule let tree canopy through at 5–13 pts/m², about 112,000 false points per tile.
   - **`arid` profile (NV).** The return must be more than 3.5 m above ground. Within 1 m it may have at most 6 elevated returns, and within 0.75 m at most 6 returns beneath it. The local 1 m density must be 45 or less.
3. **Linearity.** From the 10 nearest returns within 4 m, a covariance gives `1 − σ_min/σ_max`. Points above 0.8 go to the Hough step; points above 0.6 are used for corridor scoring.
4. **Hough lines.** A probabilistic Hough transform runs on a 0.5 m raster (minimum length 25 m, gap 9 m). Collinear pieces are merged, and each line is re-scored along its own axis.

Very dense surveys (more than 12 pts/m²) are thinned at random to about 9 pts/m². This keeps run time flat and did not hurt detection in Clark County, where surveys reach 20–40 pts/m².

## 4. Corridor evidence (`evidence.py`)
For any line (a road piece, a mapped line, or a gap), the wire points within a lateral window are projected onto it.
- **Best offset.** The peak of a 0.5 m histogram of lateral offsets, smoothed over 2 m.
- **`cover`.** The share of 2 m bins along the line that have a return within ±1 m of that offset.
- **`contrast`.** Returns at the offset, divided by the background density more than 4 m from it.
- **`hag`.** The median wire height.
- **Building mask.** Returns within 1.5 m of a building footprint are dropped, and so are returns under 4.5 m. Roof eaves were the main false positive in visual checks.

| Tier | Rule | Measured precision |
|---|---|---|
| Strong | cover ≥ 0.2, contrast ≥ 6, hag ≥ 5 m | About 95% in NV, 36/36 in PA |
| Weak (gap fill only) | PA: cover ≥ 0.05, contrast ≥ 3. NV: cover ≥ 0.1, contrast ≥ 4, n ≥ 6 | About 50% on its own; used only between confirmed lines |
| Urban (NV, optional) | In tiles with 60+ buildings: cover ≥ 0.35 and contrast ≥ 10 (off-road: cover ≥ 0.45) | Fixed false lines in Carson City (7/12 before) |

## 5. County lines (`lines.py`)
- **Road sides.** Every TIGER road (classes S1100–S1740) is cut into pieces of about 100 m. Each side is scored 1.5–25 m out. A strong side becomes an offset copy of the road at the measured offset.
- **Pole-chain road sides** (`lidar_kind = road_side_poles`, added in PA batch 6). Some surveys return almost no points on thin distribution wires but do hit poles and crossarms, which show up as single dots every 30–40 m along a street. Lycoming County PA (survey `USGS_LPC_PA_South_Central_B2_2017`) is the clearest case: the standard rule found 33 km. A road side that fails the wire rule is re-scored with 30 m bins and no linearity filter. It's kept when it has:
  - Returns at one steady offset in at least 60% of the 30 m bins.
  - Contrast of at least 4 against the background.
  - A median height of 5–16 m, which is pole height. Taller isolated returns are mostly trees.

  Two checks follow during de-duplication. A pole chain within 20 m of a wire line, along more than half its length, is dropped as a shadow of that line. A pole chain stays `standard` only if it belongs to a run of at least 300 m of connected lidar lines. Shorter runs, such as streetlights in a cul-de-sac or a few roadside trees, are exported as `low_review` with `lidar_status = pole_chain_short`. In dense urban tiles with `urban_rule` on, pole chains are dropped, because there they are mostly streetlights.

  QA on Lycoming and Cumberland: about 10 of 12 long pole chains are plausible lines over NAIP. That's slightly below the wire tier. The main false positive is streetlights along subdivision collector roads where distribution is underground. Filter on `lidar_kind` to exclude them.
- **Off-road lines.** Hough lines that pass cover ≥ 0.3, contrast ≥ 6 and hag ≥ 5 within ±3 m of their own axis. These catch rear-lot, cross-field and cross-country lines.
- **Mapped lines.** OSM lines (and any `extra_lines`) are cut into 100 m pieces and scored within ±10 m. The share of each line with strong evidence gives its `lidar_status`.
- **Only new length is kept.** Length within 15 m of an OSM line is removed.
- **De-duplication.** This was the main lesson from NV, where it cut the line total by 19%. Wire road-side lines are kept first, then pole-chain road sides, then off-road lines, each by cover, highest first. A line more than half within 6 m of a kept line is dropped; otherwise only its new part is kept.
- **Length above 14 m** is labelled `unknown (high conductors)`. These are usually sub-transmission or transmission.

## 6. Continuity gap fill (`gapfill.py`)
This answers "the line clearly continues but there's a gap".

- **Candidates.** Road-side pieces that aren't strong, next to a confirmed line on the same side.
  - Confirmed lines are the final lidar lines, OSM distribution, and extra lines that lidar partly confirms.
  - The offset comes from the piece's own evidence, or from the neighbouring line.
- **Skipped candidates.** A candidate is skipped if more than half of it is already within 8 m of a line, or if a line already runs within 20 m (the other side of the road).
- **Chains.** Candidates that touch are joined into chains. A chain is filled only if:
  - Confirmed lines touch it at both ends, running the same way (within 35°); a T-junction does not count.
  - It is 1 km long or less.
  - It has evidence on every piece, or exactly one evidence-free piece of 120 m or less that is not a 4WD track or driveway (`single_missing_span`).
- **Duplicates.** Fills within 22 m of another fill are reduced to one, keeping the evidence-backed fill first.
- **End snap.** Line ends less than 40 m apart that point at each other (within 30°) are joined.
- **Pole-only fills.** Fills supported only by poles (OSM or Mapillary) get `confidence = low_review`. They were about 6 in 10 plausible.

## 7. Frontier expansion (`frontier.py`, populated mode)
Each final line or strong Hough line with conductors at 14 m or less is extended 60 m past each end. Any unprocessed tile it lands in is queued, and then the county is re-run.

In Nevada this converged after 3 rounds (about 140, 13 and 28 tiles). For a state run with `tile_selection: all`, it is unnecessary.

## 8. Alignment into continuous lines (`align.py`, runs inside `package`)
Steps 5 and 6 produce one feature per ~100 m road piece, each at its own measured offset, with short gap fills in
between. `align.align()` turns that into one feature per line. It runs per county, in UTM, in this order
(defaults in brackets; all are keyword arguments of the functions named):

| # | Function | What it does |
|---|---|---|
| 1 | `osm_shadow` | Cuts out lidar / gap-fill stretches running alongside a mapped line (heading within 25°): within [20 m] of mapped transmission (`osm_power = line`), [15 m] of other mapped lines. Leftovers under [40 m] are dropped; if less than half a line survives, all of it goes. A stretch across a road from the mapped line is kept (one line on each side of a wide road). |
| 2 | context split | Non-distribution lines (mapped transmission, lidar `unknown (high conductors)`) are set aside as **context**: they took part in step 1 only and are not chained, bridged, merged or used to block a join. |
| 3 | `_align` | **Road axes**: TIGER roads merged by name. Each piece that fits an axis (≥ 80 % of its points within 30 m, heading within 25°) gets a station range and a signed offset. On one axis and side, pieces with station gaps ≤ [100 m] and offsets within [15 m] (6 m next to transmission) form a chain, redrawn as one line along the axis at the length-weighted median offset (wire 3, pole chain 2, fill 1). With an OSM line in the chain, the OSM offset wins, lidar beside it is removed and the ends land exactly on it; OSM geometry never changes. Then: off-road dashes in one corridor redrawn as one smoothed centre line (`_offroad_corridors`), collinear off-road pieces joined up to 120 m (`_chain_offroad`), free ends within 8 m joined (`_snap_ends`), ends up to 12 m short of a line moved onto it (`_snap_to_lines`). |
| 4 | `short_beside_osm` | Lines under 300 m that run ≥ 70 % alongside a longer mapped line are dropped, even across a road. |
| 5 | `_filter_poles` | Poles (OSM + cached Mapillary) within 40 m of an interstate or ramp (MTFCC S1100 / S1630) or 3 m of any road centreline are ignored (highway and median lighting). |
| 6 | `road_bridge` | **Road-corridor bridge.** On one axis and side, pieces within 6 m of the same offset form a run; a run qualifies with ≥ 300 m detected and ≥ 40 % of its span. Gaps inside a qualifying run are bridged when ≤ 400 m; ≤ 800 m with other lidar covering ≥ 10 % of the gap's inner part; ≤ 1,200 m between qualifying runs when poles confirm it (≥ 1 per 200 m, min 2). Not on bends (chord/road ≥ 0.85), not where the other side overlaps (a crossing), not beside an existing line (> 50 % within 8 m), not between two OSM lines. Standard if both ends standard, or poles confirm and one end is standard. `gap_fill_class = road_bridge`. |
| 7 | `corridor_bridge` | **Straight-line bridge** for lines broken into collinear dashes anywhere (also across road-name changes): ends facing within 10°, lateral ≤ 15 m, pieces ≥ 50 m each and ≥ 200 m together; gap ≤ 600 m, ≤ 1,000 m if both pieces ≥ 300 m or poles confirm it. No bridge across another line or beside one. `gap_fill_class = corridor_bridge`. |
| 8 | `merge_simple_chains` | Lidar lines, fills and bridges meeting end to end (ends ≤ 2 m apart, or ≤ 8 m when facing within 30°) become one feature **only** where exactly two ends meet and nothing else touches. Confidence follows the majority of length; `gap_evidence` lists km by kind; mixed lines get `gap_fill_class = combined` and a source like `Lidar (USGS 3DEP) + gap fill`. OSM lines never merge. |
| 9 | `resolve_side_overlaps` | Rural only (≤ 3 other roads within 120 m). Lines on opposite sides of one road ≤ 20 m apart: a staggered overlap of 20–400 m becomes a **side switch** (side with more lidar keeps the overlap; the other is cut back; a crossing `side_switch` fill joins them). A contained line ≤ 300 m with weaker evidence is dropped as a duplicate. Then step 8 runs again. |
| 10 | return | Distribution results + the context lines (unchanged). |

`merged_parts` records how many original pieces a feature came from. Turn the step off with `align: {enabled: false}`,
bridges with `align: {bridge: false}`, pole evidence with `align: {pole_evidence: false}`.

**Poles never create a line on their own.** Drawing lines from pole rows alone was tested (Nevada, Nov 2026): most rows
had no lidar wire evidence and were streetlights or sign poles, so it was removed.

Effect: Westmoreland 28,700 features → 11,200 at v16; Pennsylvania 35 counties at v25: 151,893 distribution lines,
71,748 standard. Nevada v10: 419 road bridges (99 km), 144 pole-supported.

Known limits:
- In wide transmission corridors a separate lidar line within 20 m of a mapped transmission line is removed with the true duplicates.
- Bent off-road corridors are joined end to end rather than redrawn.
- In town street grids side switches are not resolved (both sides of a street often carry a line).
- `_fit` uses the TIGER road geometry; where TIGER is offset from the real road, offsets inherit the error.

Performance: `_fit` is vectorized (shapely 2) and memoized per county, and road axes are built once; a large county
(Washington PA, 5,300 lines) aligns in about 25 s.

## 9. Packaging (`package.py`)
1. Per county (`county_features_cached`): mapped lines (+ `lidar_status`), lidar lines, gap fills → `align.align()`.
   The result is cached in `<county>/package_cache.pkl`, keyed on the county's input files, the code of
   `align.py` / `inputs.py` / `lines.py` and the align / threshold config; unchanged counties are reused.
2. Across counties: `dedupe_across_counties` drops lidar / fill lines duplicating a neighbour's (boundary tiles are
   processed by both counties); `join_across_counties` joins line ends meeting at a county boundary (≤ 15 m).
3. `output.distribution_only` (default true): keep `power_type` `distribution` / `distribution (inferred)` only.
4. Write `<STATE>_power_lines.geojson` (every feature a MultiLineString, asserted) and
   `<STATE>_summary_by_county.csv` (km by kind from the final features, building coverage within 100 m, surveys).

## 10. State-level steps after the counties are combined (`network.py`, `utility.py`, `checks.py`)
1. **Clip and label.** Lines are cut at the edge of the processed counties (tiles on an edge are processed whole, so
   lines reached up to 600 m into unprocessed neighbours) and `county` is the processed county holding most of a line.
   That county's own run draws the cut-off part later. Pieces under 5 m are dropped.
2. **Network snapping.** A line end that touches nothing moves onto the nearest point of another line when that point
   is within 5 m (any direction), within 25 m and no more than 60° off the line's own direction (a tap that stops
   short of the line it feeds), or - between two standard lines - within 60 m and 30° (the last span before a
   junction, missed by the lidar). Sideways snaps beyond 5 m are refused: they would join parallel circuits on
   opposite sides of a road. Each line is then split where another line ends on it; nodes merge within 0.2 m.
   On PA v31 this cut dangling ends from 88 % to about 64 % (standard lines: 57 % to about 53 %). Most of what remains
   is short `low_review` pole chains with 50-400 m gaps, which only the evidence-based bridges of §8 may close.
3. **Utility.** HIFLD Electric Retail Service Territories; the smallest territory holding the line's midpoint.
4. **County checks.** See `checks.py` and RUNBOOK §5: a county far weaker than its neighbours, or with lidar on less
   than 90 % of its tiles, stops the release until it is fixed or acknowledged with a note that goes into the README.
