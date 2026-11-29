## New in v32 (23 Nov 2026): fixes from the v31 review
Same 40 counties and the same line detection as v31. Every figure in this README, including the county notes below, is
now computed from the final GeoJSON.

- **Network.** Line ends that stop short of another line are snapped onto it, and lines are split at the junctions into
  a node/edge table (`PA_network_nodes.csv`, `PA_network_edges.csv`). Each line has `network_id` (its connected group)
  and `network_km`. See "Network" below for what is connected and what is not.
- **County labels and boundaries.** Lines are cut where they leave the 40 processed counties (they used to run up to
  600 m into Westmoreland, Clarion, Wyoming and other unprocessed counties), and `county` is now the county holding most
  of the line.
- **IDs.** Every line has a unique `line_id`. The 78 straight-line bridges and side switches without one now have one
  (`-CB-`, `-SS-`); a line split in two during alignment gives its second piece a `-2` suffix. The build now stops if an
  id is missing or repeated.
- **`lidar_wire_cover`** is null for pole chains. Their value (for example 0.67) was not a wire measurement but the share
  of 30 m stretches with poles, often 2 of 3 on a 100 m road piece. It is now in `lidar_pole_cover`.
- **New fields:** `lidar_survey` and `lidar_year` (the survey each lidar line comes from), `utility`, `utility_type` and
  `utility_overlap` (from the HIFLD retail service territories), `network_id`, `network_km`. `PA_km_by_utility.csv`
  gives km per utility. The territories are coarse (mostly drawn from whole counties, last validated 2018): the
  investor-owned utility is named unless a municipal system has a real town outline; overlapping co-ops are listed in
  `utility_overlap` and may be the actual utility in rural areas.
- **County checks.** Each county is compared with its neighbours, and the release stops on a county that is far weaker
  unless it carries a note (see "County checks" below). Every county now has a check image, York included.

## County notes
The figures below come from the final file. The five counties that fail the county checks are listed with their notes
under "County checks" further down; this section adds context.

- **York**: {{york.features}} lines, {{york.features_standard}} standard; lidar on {{york.tile_lidar_pct}} of the tiles with buildings. The
  interior has no lidar in the cloud copy of 3DEP (checked: zero points at York city), so lines stop where the 2017
  survey ends. `check_york_lines.jpg` shows this through Hanover: lines in the west of town, none in the east.
  `check_york_coverage.png` maps it for the whole county. Fix: the 2024 survey (below).
- **Lycoming**: {{lycoming.features}} lines, {{lycoming.features_standard}} standard, {{lycoming.std_km_per_km2}} standard km per km²;
  pole chains are {{lycoming.pole_chain_pct}} of its lines. Read it as a lower-confidence county until the 2024 survey is processed.
- **Erie**: {{erie.features}} lines, {{erie.features_standard}} standard ({{erie.std_km_per_km2}} km per km² of land); pole chains
  {{erie.pole_chain_pct}}. Lower-confidence county.
- **Crawford**: {{crawford.features}} lines, {{crawford.features_standard}} standard, {{crawford.bldg_cov_pct}} of buildings within 100 m
  of a line. New in this release: the county check showed that the north of Crawford is as weak as Erie (same survey
  block); Meadville and the south are well covered (`check_crawford_coverage.png`).
- **Philadelphia**: {{philadelphia.features}} lines, {{philadelphia.bldg_cov_pct}} of buildings within 100 m of a line. Low by design.
- **Pole-chain-heavy counties** (pole chains as a share of lines): Lebanon {{lebanon.pole_chain_pct}}, Dauphin {{dauphin.pole_chain_pct}},
  Cumberland {{cumberland.pole_chain_pct}}, Franklin {{franklin.pole_chain_pct}}, Adams {{adams.pole_chain_pct}}. They pass the county checks
  (density and building coverage close to their neighbours), but their lines rest more on pole chains, which spot checks
  put at 8 to 10 genuine out of 12. Filter `lidar_kind != 'road_side_poles'` for a stricter network.
- **Potter and Greene** are rural and lightly built; their low density is expected and they pass the checks.
- **Counties added in v27 to v31**: Lebanon {{lebanon.features}} lines ({{lebanon.features_standard}} standard), Dauphin
  {{dauphin.features}} ({{dauphin.features_standard}}), Adams {{adams.features}} ({{adams.features_standard}}), Mercer {{mercer.features}}
  ({{mercer.features_standard}}), Lawrence {{lawrence.features}} ({{lawrence.features_standard}}). These replace the counts in the
  v27 to v31 notes, which were taken before cross-county joining.

## Completeness against utility figures
PECO reports about 13,000 miles of overhead distribution (about 21,000 km). Lines in PECO's territory here come to
{{utility_km.peco}} km ({{utility_std_km.peco}} km standard), and most of PECO's area (Bucks, Chester, Delaware,
Montgomery, Philadelphia) is processed except Delaware County. PPL reports nearly 47,000 miles of distribution lines in
total, overhead and underground; lines in PPL's territory here come to {{utility_km.ppl_electric}} km ({{utility_std_km.ppl_electric}} km
standard), and only part of PPL's territory is processed. Use these as a rough guide to recall: the file is a lower
bound. `PA_km_by_utility.csv` has every utility.

## The 2024 lidar (PA_17County_D24)
USGS published a 2024-25 leaf-off survey of 17 counties in May 2026. It covers York, Lycoming, Cumberland, Adams,
Franklin, Luzerne, Allegheny, Chester, Philadelphia and Montgomery almost fully, and part of Dauphin, Lebanon, Berks,
Bucks and Schuylkill. It is only on the USGS download site, not in the cloud copy plmap streams from: about 22,400 files
and 2.9 TB for these 15 counties (York alone 233 GB). plmap can now use it ahead of the older surveys
(`local_laz ... prefer: true`, RUNBOOK §7) once the files are downloaded; it has not been processed yet.

## Method
How lines are found, aligned, bridged and merged is unchanged since v19; see "How lines are found" below and
`docs/PROJECT_HISTORY.md` in the plmap package for each step and why it was added.
