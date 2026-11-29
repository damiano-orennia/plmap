# Output schema

## `<STATE>_power_lines.geojson`
- **Geometry.** Every feature is a **MultiLineString** in WGS84 (lon/lat, CRS84). Coordinates are rounded to 1e-7°, about 1 cm. The package step fails if any other geometry type appears.
- **Content.** Distribution lines only (`output.distribution_only`, default true): `power_type` `distribution` (OSM `minor_line` / `cable`) or `distribution (inferred)` (lidar, gap fills, combined lines). Transmission and `unknown (high conductors)` lines are used during alignment as context and then left out.
- **Properties.** Every feature has the same keys; a key is null where it doesn't apply.

| Field | Values | Meaning |
|---|---|---|
| `line_id` | e.g. `ALLEGH-LID-00012`, `-GF-`, `-OSM-`, `-LN-` (aligned / merged line), `-BR-` (road bridge), `-CB-` (straight-line bridge), `-SS-` (side switch); a suffix `-2` marks the second piece of a line split during alignment | Unique and non-null in the file (the package step fails otherwise). Not stable across runs. |
| `county` | county key, e.g. `allegheny` | The processed county holding most of the line's length. Lines are cut at the edge of the processed counties (`output.clip_to_processed`). |
| `source` | `Lidar (USGS 3DEP)`, `Gap fill`, `OpenStreetMap (via Overture <release>)`, the `extra_lines` source name, or a combination such as `Lidar (USGS 3DEP) + gap fill` for a merged line | |
| `confidence` | `standard` / `low_review` | `standard` is the network. `low_review` holds short pole chains, pole-only gap fills, urban-borderline lidar lines, bridges with a low_review end, and merged lines that are mostly low_review. |
| `power_type` | `distribution`, `distribution (inferred)` | In the deliverable. Inside the pipeline also `transmission` (OSM `line`) and `unknown (high conductors)` (median wire height above 14 m); both are left out of the output. |
| `osm_power` | `line`, `minor_line`, `cable` | OSM only. |
| `name` | | OSM only. |
| `lidar_status` | `confirmed`, `partial`, `not_confirmed`, `no_lidar`, `urban_borderline`, `pole_chain_short` | For mapped lines: share of length with strong evidence (≥ 0.5 confirmed; ≥ 0.2, or weak ≥ 0.5, partial). `no_lidar` when less than half the line was in processed lidar. For lidar lines: `confirmed`, or `urban_borderline` / `pole_chain_short` (both `low_review`). |
| `lidar_confirmed_share` | 0–1 | Mapped lines only. |
| `lidar_kind` | `road_side` / `road_side_poles` / `off_road` | Lidar lines only. `road_side_poles` lines were found from a chain of pole-height returns along a road rather than from wire returns (see APPROACH §5). |
| `wire_height_m` | metres | Median height of the wire returns above ground. |
| `lidar_wire_cover` | 0–1 | Share of 2 m bins with a wire return. Null where wire cover was not measured (pole chains, OSM lines, most bridges). |
| `lidar_pole_cover` | 0–1 | Pole chains: share of 30 m bins with pole-height returns at the line's offset. On a 100 m road piece this is k/3 or k/4, so values such as 0.67 and 0.75 repeat. |
| `lidar_contrast` | ≥ 0 | Wire returns at the offset against the background. |
| `gap_fill` | 0 / 1 | |
| `gap_fill_class` | `lidar_weak`, `single_missing_span`, `end_snap`, `pole` (APPROACH §6); `road_bridge`, `corridor_bridge`, `side_switch`, `combined` (APPROACH §8) | `combined` = a merged line containing both lidar and gap-fill length. |
| `gap_evidence` | text | Plain-language reason for the fill, e.g. `same line on both sides along the road; gap 520 m; 4 poles along the gap (OSM/Mapillary)`. For merged lines: km by kind (`lidar standard 1.20; gap fill standard 0.31`). |
| `merged_parts` | integer | For lines built by the alignment step: how many lidar / gap-fill pieces were merged into this continuous line. Empty otherwise. |
| `lidar_survey`, `lidar_year` | survey name, year flown | Lidar lines, gap fills and merged lines: the 3DEP survey of the tile holding the line's midpoint, and the year it was flown (first year in the survey name). Null for OSM lines. |
| `network_id` | integer | Connected group after network snapping (`network.py`); 1 is the largest group in the state. |
| `network_km` | km | Total length of that group. |
| `utility`, `utility_type` | e.g. `PECO ENERGY CO`, `INVESTOR OWNED` | Retail utility whose territory holds the line's midpoint (HIFLD Electric Retail Service Territories, EIA-861 based, validated 2018; served by PNNL since HIFLD Open closed). Territories are coarse (mostly whole counties) and overlap: a municipal system wins where it is a real town outline (under 150 km²), otherwise the investor-owned utility, otherwise a co-op, otherwise a municipal system drawn as a whole county. Null outside every territory. |
| `utility_overlap` | names, `; `-separated | Other territories (co-ops, investor-owned) that also contain the midpoint. In rural areas the co-op may be the actual utility. |

## `<STATE>_network_nodes.csv` / `<STATE>_network_edges.csv`
Line ends are snapped onto the line they meet (`network` config: within 5 m any direction; 25 m and no more than 60° off
the line's direction; 60 m and 30° between standard lines), then each line is split where another line ends on it.
| File | Columns |
|---|---|
| nodes | `node_id`, `lon`, `lat`, `degree` (edges meeting; 1 = dangling end), `network_id` |
| edges | `edge_id`, `line_id`, `part` (index in the MultiLineString), `start_m` / `end_m` (distance along that part in EPSG:5070 metres), `from_node`, `to_node`, `length_m`, `network_id`, `county`, `confidence` |
Edge geometry: `tools/network_edges.py` (shapely `substring` of the part between start_m and end_m).

## `<STATE>_county_checks.csv`
Per county: `tile_lidar_share`, `built_cells` / `built_cell_share` (2 km cells with 50+ buildings that contain a standard
line), `std_km_per_km2`, `bldg_cov`, `pole_chain_share`, the neighbours' medians (`*_ref`), `flags`, `status`
(`pass` / `acknowledged` / `FAIL`) and the acknowledgement `note`. See `plmap/checks.py`.

## `<STATE>_km_by_utility.csv`
`utility`, `km`, `standard_km`, `features`.

## `<STATE>_summary_by_county.csv`
| Column | Meaning |
|---|---|
| `lidar_km`, `lidar_borderline_km` | New lidar line, excluding length within 15 m of OSM lines. |
| `fill_<class>_km` | Gap-fill length by class. |
| `osm_distribution_km` | OSM distribution length in the county. |
| `buildings` | Number of buildings in the county. |
| `bldg_within100m_mapped` | Share of buildings within 100 m of a mapped line. |
| `bldg_within100m_with_lidar` | The same share with lidar lines added. |
| `bldg_within100m_with_fills` | The same share with gap fills added too. |
| `lidar_surveys` | 3DEP surveys used. |
| `features`, `features_standard` | Delivered lines in the county (after alignment and the distribution filter). |
| `lidar_standard_km`, `lidar_low_review_km` | Delivered lidar-only lines. |
| `gap_fill_standard_km`, `gap_fill_low_review_km` | Delivered gap fills and bridges. |
| `combined_standard_km`, `combined_low_review_km` | Delivered merged lines (lidar + fills). |
| `mapped_km` | Delivered OSM distribution. |
| `dangling_end_share` | Share of the county's line ends with no other line within 5 m (after network snapping). |
| `km_in_groups_ge_1km_share` | Share of the county's km in connected groups of 1 km or more. |
| `largest_group_km` | km of the county's lines in its largest connected group. |

## Per-county working files (`<workdir>/<STATE>/counties/<county>/`)
| File | Content |
|---|---|
| `plan.json` / `plan_summary.json` | The tiles and the survey chosen for each. |
| `lidar_cov.npz` | Coverage grid. |
| `tiles/<tx>_<ty>.npz` / `.json` | Wire points (xyz, hag, linearity) and Hough lines per tile. Tile (tx, ty) covers `[tx·600, (tx+1)·600] × [ty·600, (ty+1)·600]` in the county's UTM CRS. |
| `roadside.parquet` | Evidence for every road piece and side (geometry as WKT in UTM). |
| `mapped_scores.parquet` | Evidence for every 100 m piece of mapped lines. |
| `lines_raw.pkl`, `lines_final.pkl`, `gapfills.pkl` | Intermediate pandas pickles. Geometries are shapely objects in UTM. |
| `package_cache.pkl` | The county's aligned features from the last `package` run, with a fingerprint of its inputs, code and config. Safe to delete. |
| `inputs/` | `roads` (TIGER zip), `buildings.parquet`, `osm_lines.geojson`, `osm_poles.parquet`, `mapillary_poles.parquet` (if fetched). |
