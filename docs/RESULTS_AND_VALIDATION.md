# Results and validation (Nov 2026)

## Pennsylvania: Lackawanna, Indiana, Westmoreland, Allegheny (every tile)
| County | New lidar line | Gap fills (standard) | Pole-only fills (review) | Buildings within 100 m: OSM → with lidar |
|---|---|---|---|---|
| Lackawanna | 346 km | 47 km | 0.2 km | 4.3% → 37.9% |
| Indiana | 634 km | 86 km | 5.3 km | 2.0% → 41.8% |
| Westmoreland | 583 km | 81 km | 5.0 km | 2.9% → 28.3% |
| Allegheny | 715 km | 115 km | 20.3 km | 9.1% → 34.3% |

- **Lidar:** 3DEP Western PA 2019 and Northcentral 2019, at 5–13 pts/m². OSM distribution in these four counties is 555 km.
- **Precision, 60 of 60.** Random lidar lines all showed a genuine wire trace on NAIP: 36 in the pilot, 12 in Allegheny, and 12 in farmland, forest and mine tiles.
- **Recall.** Lidar confirms 12–24% of OSM distribution length, and less where lines are buried (downtown Pittsburgh) or under canopy. So the output **undercounts**, and a missing line is not proof of absence.
- **Processing all tiles instead of populated ones added only 4%** (60 km) in the pilot counties. Nearly all distribution sits near buildings or roads.

## Nevada: Carson City, Storey, Washoe, Lyon, Douglas, Clark
- **917 km of new lidar line and 69 km of gap fills.**
- **Lidar:**
  - Reno–Carson 2017.
  - West-Central Earth MRI 2020.
  - Clark County 2018 and 2022.
  - Southern NV 2023.
  - Las Vegas 2016.
- **Precision, 56 of 60:**
  - Lyon 23/24.
  - Washoe 12/12.
  - Clark 10/12.
  - Frontier lines 11/12.
- **Carson City needed the urban rule.** It was 7/12 before it.
- **v3 overstated new line by 19%** (1,049 km against 845 km) because it didn't de-duplicate overlapping road-side detections. De-duplication is now built in.
- **Existing satellite lines, graded by lidar.** These are the Perplexity lines from the original NV file. Lidar strongly confirms:
  - 31% of Lyon's standard satellite lines and 14% of its "relaxed pass" lines, against 50% for OSM distribution.
  - 9% of Clark's satellite lines.
- **No public lidar:** Pahrump (Nye), north Washoe, and outlying parts of Clark and Douglas.

## Gap fill checks
| Class | PA | NV |
|---|---|---|
| `end_snap` | 12/12 plausible | 12/12 plausible |
| `lidar_weak` | About 11/12 | About 10/12 (with the stricter NV thresholds) |
| `single_missing_span` | About 11/12 | Not checked separately |
| `pole` (review only) | About 6/10 | n/a |

## What was tried and dropped
- **Satellite pole detector (PA).** A fully convolutional heatmap network on NAIP 2022 RGBN, trained on 36,700 OSM poles.
  - It finds 28% of held-out poles; most of the rest are under canopy.
  - About 2 of 12 satellite-only lines were plausible, and only 16% of its road sides had lidar evidence.
  - Used for gap fills, it was about 6 in 12 plausible.
  - **Not included in this package.** It's worth revisiting only with 15–30 cm imagery, for areas without lidar.
- **NAIP road-side CNN (NV).** Strips 0–22 m from the road, with 2019 and 2022 imagery.
  - AUC 0.67–0.69; a pretrained ResNet-18 did no better.
  - With Mapillary it gave 40–44% precision at about 10% recall.
  - Not good enough to add lines.
- **Lidar pole detection.** In PA it mostly found tree trunks, about 700 per tile.
- **Pole-only evidence** (Mapillary, OSM poles). Too loose to add lines automatically, so it goes to the review layer only.

## Re-test of this package
After refactoring, `python -m plmap all` was re-run on two small areas, and `tests/` passes (18 tests as of v1.1).

| Area | Old pipeline | This package | Note |
|---|---|---|---|
| Murrysville PA (36 tiles) | 21 strong road sides, 1.6 km of lines | 24 strong road sides, 2.3 km | The package also scores road pieces that cross the test-box edge. |
| Silver Springs NV (33 tiles, `arid`, `populated` + frontier) | 5.4 km of new lines | 7.4 km | The production NV file also subtracted length near the Perplexity satellite lines. |

## Rebuild check, 1.3.0 (29 Nov 2026)
After the workspace reset, plmap was rebuilt from the 1.2.0 package and checked against the last delivery, PA v49
(made with 1.2.1). Commands and full results: CHANGELOG 1.3.0.

| Check | Result |
|---|---|
| Montour reprocessed from its first tile (1,058 tiles) vs Montour in v49 | 734 vs 744 lines; 99.6 % / 99.7 % of km within 5 m both ways; bridges, side switches and duplicates as in v49 (190/189, 56/56, 5/5, 5/5). All differences within 700 m of the county edge (cross-county joins in v49). |
| Montour lines, gap fill and package with the cleaned code vs the restored 1.2.0 code | Byte-identical GeoJSON and network CSVs. |
| v49 rebuilt from itself with `base:` (release v50) | Same 212,344 features, geometry and properties; network grouping recomputed (`network_km` changed for 7,738 lines, 14 more nodes of 430,245). County-check and utility CSVs identical. |
| Fresh install from the hand-off zip (new virtual environment), smoke test `config/smoke_test.yaml` | 105 raw lidar lines, 710 road sides scored, 29 delivered features: identical to the 22 Nov reference (REVIEW_NOTES). |
| Unit tests / lint | 31 passed; `ruff` clean. |
