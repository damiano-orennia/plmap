## New in v50 (29 Nov 2026): the same 57 counties, rebuilt with plmap 1.3.0
No counties were added. On 29 Nov the workspace that ran plmap was reset and every county's working files were lost;
the delivered releases were not affected. plmap was rebuilt from the 1.2.0 package as 1.3.0 (cleaned code, same line
method) and this release was rebuilt from v49 with it. The lines are exactly those of v49: same 212,344 features,
same geometry, same properties, same county notes and checks. Only the network grouping moved slightly when it was
recomputed: `network_id` is renumbered, `network_km` changed for 7,738 lines, the node table has 14 more nodes (of
430,245), and per-county "km in groups of 1 km+" changed by at most 1.2 percentage points. Checks behind this: the rebuild compared with v49 feature by feature
(`tools/compare_releases.py`), and Montour reprocessed from its first tile with the rebuilt code: 99.6% of its lines
match v49 within 5 m, and every difference lies within 700 m of the county edge, where v49 joined Montour to its
neighbours.

## From v49 (28 Nov 2026): Wyoming County added
Wyoming County is processed with plmap 1.2.1 and the same line method as v19 to v48, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 348 road bridges (52 km) and 104 straight-line bridges (16 km), switched sides 11 times and dropped 20 duplicates. The release now covers 57 counties.

**Wyoming note:** the whole county is flown by PA_Northcentral_B5_2019 (as Susquehanna). Wyoming has {{wyoming.features}} lines, of which {{wyoming.features_standard}} are standard, and {{wyoming.bldg_cov_pct}} of buildings are within 100 m of a line; standard density is {{wyoming.std_km_per_km2}} km per km². Tunkhannock is covered street by street, almost entirely with standard lines, including the line carried over the Susquehanna on the Route 29 bridge (see `check_wyoming_lines.jpg`). Pole chains are just over half of the county's lines.

## From v48 (28 Nov 2026): Fulton County added
Fulton County is processed with plmap 1.2.1 and the same line method as v19 to v47, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 204 road bridges (27 km) and 50 straight-line bridges (8 km), switched sides 9 times and dropped 9 duplicates. (Wyoming was added in v49.)

**Fulton note:** almost the whole county is flown by PA_Northcentral_B1_2019, with a sliver of South_Central_B1_2017 in the north. The survey picked up poles but few wires here: about 87% of Fulton's lines are pole chains and nearly three quarters are low_review. Fulton has {{fulton.features}} lines, of which {{fulton.features_standard}} are standard, and {{fulton.bldg_cov_pct}} of buildings are within 100 m of a line; standard density is {{fulton.std_km_per_km2}} km per km². In McConnellsburg the main roads and the older grid have lines, but many residential side streets do not (see `check_fulton_lines.jpg`). Treat Fulton as a lower bound.

## From v47 (28 Nov 2026): Jefferson County added
Jefferson County is processed with plmap 1.2.1 and the same line method as v19 to v46, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 488 road bridges (72 km) and 173 straight-line bridges (29 km), switched sides 32 times and dropped 52 duplicates. (Fulton was added in v48.)

**Jefferson note:** almost the whole county is flown by PA_WesternPA_2_2019 (as Clarion and most of Armstrong), with slivers in the north by PA_Northcentral_B2_2019 and B3_2019. Jefferson has {{jefferson.features}} lines, of which {{jefferson.features_standard}} are standard, and {{jefferson.bldg_cov_pct}} of buildings are within 100 m of a line; standard density is {{jefferson.std_km_per_km2}} km per km². Brookville is covered street by street, almost entirely with standard lines (see `check_jefferson_lines.jpg`). The survey records wires well here: pole chains are about two fifths of the county's lines, and about a quarter are off-road (cross-country) wires.

## From v46 (27 Nov 2026): Mifflin County added
Mifflin County is processed with plmap 1.2.1 and the same line method as v19 to v45, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 238 road bridges (27 km) and 65 straight-line bridges (14 km), switched sides 6 times and dropped 5 duplicates. (Jefferson was added in v47.)

**Mifflin note:** almost the whole county is flown by USGS_LPC_PA_South_Central_B1_2017 (as Juniata and Columbia), with a strip in the north by PA_Northcentral_B2_2019. Mifflin has {{mifflin.features}} lines, of which {{mifflin.features_standard}} are standard, and {{mifflin.bldg_cov_pct}} of buildings are within 100 m of a line; standard density is {{mifflin.std_km_per_km2}} km per km². Lewistown and Burnham are covered on many streets, with a mix of standard and low_review lines, but there are gaps between them and on newer residential streets (see `check_mifflin_lines.jpg`). Pole chains are nearly nine tenths of the county's lines, so treat Mifflin as a lower bound and filter `lidar_kind != 'road_side_poles'` for a stricter network.

## From v45 (27 Nov 2026): Juniata County added
Juniata County is processed with plmap 1.2.1 and the same line method as v19 to v44, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 247 road bridges (27 km) and 70 straight-line bridges (12 km), switched sides 3 times and dropped 8 duplicates. (Mifflin was added in v46.)

**Juniata note:** almost the whole county is flown by USGS_LPC_PA_South_Central_B1_2017 (as Columbia), which records wires poorly here: nearly all of Juniata's lines (about 96%) are pole chains. Juniata has {{juniata.features}} lines, of which {{juniata.features_standard}} are standard, and {{juniata.bldg_cov_pct}} of buildings are within 100 m of a line; standard density is {{juniata.std_km_per_km2}} km per km². In Mifflintown and Mifflin the main streets have lines, mostly low_review, but the newer residential streets have none (see `check_juniata_lines.jpg`). Treat Juniata as a lower bound and a lower-confidence county until a newer survey is available.

## From v44 (27 Nov 2026): Susquehanna County added
Susquehanna County is processed with plmap 1.2.1 and the same line method as v19 to v43, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 681 road bridges (98 km) and 224 straight-line bridges (42 km), switched sides 25 times and dropped 40 duplicates. (Juniata was added in v45.)

**Susquehanna note:** the whole county is flown by PA_Northcentral_B5_2019. Susquehanna has {{susquehanna.features}} lines, of which {{susquehanna.features_standard}} are standard, and {{susquehanna.bldg_cov_pct}} of buildings are within 100 m of a line; standard density is {{susquehanna.std_km_per_km2}} km per km². Montrose is covered street by street, almost entirely with standard lines (see `check_susquehanna_lines.jpg`). The county is rural (dairy farms, woodlots and many small lakes), and pole chains are a little over half of its lines; filter `lidar_kind != 'road_side_poles'` for a stricter network.

## From v43 (26 Nov 2026): Clarion County added
Clarion County is processed with plmap 1.2.1 and the same line method as v19 to v42, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 580 road bridges (81 km) and 269 straight-line bridges (49 km), switched sides 28 times and dropped 36 duplicates. (Susquehanna was added in v44.)

**Clarion note:** almost the whole county is flown by PA_WesternPA_2_2019 (as most of Armstrong), with a small part by PA_WesternPA_4_2019. Clarion has {{clarion.features}} lines, of which {{clarion.features_standard}} are standard, and {{clarion.bldg_cov_pct}} of buildings are within 100 m of a line; standard density is {{clarion.std_km_per_km2}} km per km². Clarion borough is covered almost street by street with standard lines (see `check_clarion_lines.jpg`). The survey records wires well here: pole chains are under half of the county's lines, and many lines are off-road (cross-country) wires. The wooded Clarion River valley and Cook Forest in the north have few lines.

## From v42 (26 Nov 2026): Armstrong County added
Armstrong County is processed with plmap 1.2.1 and the same line method as v19 to v41, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 750 road bridges (86 km) and 235 straight-line bridges (38 km), switched sides 18 times and dropped 55 duplicates. (Clarion was added in v43.)

**Armstrong note:** the whole county is flown by the 2019 Western PA surveys (PA_WesternPA_2_2019 for about two thirds of the lines, PA_WesternPA_1_2019 for the rest, as Westmoreland and Fayette). Armstrong has {{armstrong.features}} lines, of which {{armstrong.features_standard}} are standard, and {{armstrong.bldg_cov_pct}} of buildings are within 100 m of a line; standard density is {{armstrong.std_km_per_km2}} km per km². Kittanning and West Kittanning are covered almost street by street, mostly with standard lines (see `check_armstrong_lines.jpg`). Pole chains are about two thirds of the county's lines; filter `lidar_kind != 'road_side_poles'` for a stricter network.

## From v41 (25 Nov 2026): Union County added
Union County is processed with plmap 1.2.1 and the same line method as v19 to v40, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 442 road bridges (61 km) and 110 straight-line bridges (18 km), switched sides 9 times and dropped 21 duplicates. (Armstrong was added in v42.)

**Union note:** almost the whole county is flown by USGS_LPC_PA_South_Central_B2_2017 (as Snyder and Montour), with a sliver in the northwest by PA_Northcentral_B4_2019. Union has {{union.features}} lines, of which {{union.features_standard}} are standard, and {{union.bldg_cov_pct}} of buildings are within 100 m of a line; standard density is {{union.std_km_per_km2}} km per km². In Lewisburg the old borough grid and the main roads are covered, mostly with standard lines, but the newer residential streets to the southwest have few lines (see `check_union_lines.jpg`). Western Union is forest (Bald Eagle State Forest), so lines there are sparse; pole chains are about three quarters of the county's lines, so filter `lidar_kind != 'road_side_poles'` for a stricter network.

## From v40 (25 Nov 2026): Montour County added
Montour County is processed with plmap 1.2.1 and the same line method as v19 to v39, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 189 road bridges (20 km) and 56 straight-line bridges (11 km), switched sides 5 times and dropped 5 duplicates. (Union was added in v41.)

**Montour note:** the whole county is flown by USGS_LPC_PA_South_Central_B2_2017 (as Snyder and Northumberland). Montour has {{montour.features}} lines, of which {{montour.features_standard}} are standard, and {{montour.bldg_cov_pct}} of buildings are within 100 m of a line; standard density is {{montour.std_km_per_km2}} km per km². Danville is covered almost street by street, with standard lines on most of the grid (see `check_montour_lines.jpg`). Outside Danville the county is farmland and wooded ridges, and pole chains are about four fifths of the lines; filter `lidar_kind != 'road_side_poles'` for a stricter network.

## From v39 (25 Nov 2026): Snyder County added
Snyder County is processed with plmap 1.2.1 and the same line method as v19 to v38, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 370 road bridges (42 km) and 115 straight-line bridges (19 km), switched sides 7 times and dropped 20 duplicates. (Montour was added in v40.)

**Snyder note:** the whole county is flown by USGS_LPC_PA_South_Central_B2_2017 (as Northumberland). Snyder has {{snyder.features}} lines, of which {{snyder.features_standard}} are standard, and {{snyder.bldg_cov_pct}} of buildings are within 100 m of a line; standard density is {{snyder.std_km_per_km2}} km per km². In Selinsgrove the main streets are found, but many residential streets carry only low_review pole-chain lines and a few have none (see `check_snyder_lines.jpg`); treat the county as a lower bound. Snyder is mostly farmland and forested ridges, and the 2017 survey records rural wires less well, so pole chains are a large share of the lines (about seven in eight); filter `lidar_kind != 'road_side_poles'` for a stricter network.

## From v38 (25 Nov 2026): Northumberland County added
Northumberland County is processed with plmap 1.2.1 and the same line method as v19 to v37, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 541 road bridges (63 km) and 210 straight-line bridges (37 km), switched sides 9 times and dropped 18 duplicates. (Snyder was added in v39.)

**Northumberland note:** the whole county is flown by USGS_LPC_PA_South_Central_B2_2017. Northumberland has {{northumberland.features}} lines, of which {{northumberland.features_standard}} are standard, and {{northumberland.bldg_cov_pct}} of buildings are within 100 m of a line; standard density is {{northumberland.std_km_per_km2}} km per km². Sunbury is covered almost street by street (see `check_northumberland_lines.jpg`), as are the coal towns (Shamokin, Mount Carmel). As in Columbia, the 2017 survey records rural wires less well, so pole chains are a large share of the lines (about four fifths); filter `lidar_kind != 'road_side_poles'` for a stricter network.

## From v37 (24 Nov 2026): Columbia County added
Columbia County is processed with plmap 1.2.1 and the same line method as v19 to v36, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 410 road bridges (53 km) and 128 straight-line bridges (23 km), switched sides 11 times and dropped 21 duplicates. (Northumberland was added in v38.)

**Columbia note:** almost the whole county is flown by USGS_LPC_PA_South_Central_B1_2017 (the same older survey as most of York), with a small part by South_Central_B2_2017. Columbia has {{columbia.features}} lines, of which {{columbia.features_standard}} are standard, and {{columbia.bldg_cov_pct}} of buildings are within 100 m of a line; standard density is {{columbia.std_km_per_km2}} km per km². Bloomsburg is covered almost street by street (see `check_columbia_lines.jpg`). Outside the towns the survey records wires less well, so pole chains are a large share of the lines (about three quarters); filter `lidar_kind != 'road_side_poles'` for a stricter network.

## From v36 (24 Nov 2026): Delaware County added
Delaware County is processed with plmap 1.2.1 and the same line method as v19 to v35, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 1,133 road bridges (137 km) and 302 straight-line bridges (56 km), switched sides 3 times and dropped 32 duplicates. (Columbia was added in v37.) With Delaware all of PECO's territory in Pennsylvania is processed.

**Delaware note:** the county is flown by older surveys, mainly the Delaware Valley 2015 surveys (published 2017), with the 2014 Sandy supplement and small parts of others. Delaware has {{delaware.features}} lines, of which {{delaware.features_standard}} are standard, and {{delaware.bldg_cov_pct}} of buildings are within 100 m of a line; standard density is {{delaware.std_km_per_km2}} km per km². Main roads and many residential streets are found, but as in Philadelphia, the dense rowhouse and twin-house streets of the eastern boroughs are only partly covered: many of their lines run along back alleys and under tree cover (see `check_delaware_lines.jpg`, Upper Darby). Treat it as a lower bound.

## From v35 (24 Nov 2026): Blair County added
Blair County is processed with plmap 1.2.1 and the same line method as v19 to v34, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 567 road bridges (80 km) and 278 straight-line bridges (47 km), switched sides 12 times and dropped 32 duplicates. (Delaware was added in v36.)

**Blair note:** most of the county is flown by PA_Northcentral_B2_2019, and the west by PA_WesternPA_1_2019 (as Cambria). Blair has {{blair.features}} lines, of which {{blair.features_standard}} are standard, and {{blair.bldg_cov_pct}} of buildings are within 100 m of a line; standard density is {{blair.std_km_per_km2}} km per km². Altoona is covered almost street by street (see `check_blair_lines.jpg`). The forested ridges (the Allegheny Front, Brush and Tussey Mountains) have few roads, so lines there are sparse.

## From v34 (24 Nov 2026): Cambria County added
Cambria County is processed with plmap 1.2.1 and the same line method as v19 to v33, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 968 road bridges (141 km) and 294 straight-line bridges (47 km), switched sides 53 times and dropped 68 duplicates. (Blair was added in v35.)

**Cambria note:** most of the county is flown by PA_WesternPA_1_2019 (as Fayette and Westmoreland), and the north by the PA_Northcentral 2019 surveys. Cambria has {{cambria.features}} lines, of which {{cambria.features_standard}} are standard, and {{cambria.bldg_cov_pct}} of buildings are within 100 m of a line; standard density is {{cambria.std_km_per_km2}} km per km². Johnstown, in its river valleys, is covered almost street by street (see `check_cambria_lines.jpg`). The wooded valley sides and the Allegheny Front ridge have few roads, so lines there are sparse.

## From v33 (23 Nov 2026): Fayette County added
Fayette County is processed with plmap 1.2.1 and the same line method as v19 to v32, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 1,075 road bridges (125 km) and 268 straight-line bridges (41 km), switched sides 22 times and dropped 46 duplicates. (Cambria was added in v34.)

**Fayette note:** the whole county is flown by PA_WesternPA_1_2019 (as Westmoreland). The survey records wires well: 3,868 wire lines along roads. Fayette has {{fayette.features}} lines, of which {{fayette.features_standard}} are standard, and {{fayette.bldg_cov_pct}} of buildings are within 100 m of a line; standard density is {{fayette.std_km_per_km2}} km per km². Uniontown is covered almost street by street (see `check_fayette_lines.jpg`). The forested ridges in the east (Chestnut Ridge and Laurel Hill) have few roads, so lines there are sparse.

## From v32 (23 Nov 2026): fixes from the v31 review
Same 40 counties and the same line detection as v31 (Fayette was added in v33). Every figure in this README, including the county notes below, is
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
The figures below come from the final file. The six counties that fail the county checks are listed with their notes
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
- **Potter and Greene** are rural and lightly built, so their low density is expected. Potter passes the checks. From v33, Greene is flagged on standard km per km² against Washington and Fayette and ships with a note (see "County checks"); its built-up areas and building coverage pass.
- **Counties added in v27 to v31**: Lebanon {{lebanon.features}} lines ({{lebanon.features_standard}} standard), Dauphin
  {{dauphin.features}} ({{dauphin.features_standard}}), Adams {{adams.features}} ({{adams.features_standard}}), Mercer {{mercer.features}}
  ({{mercer.features_standard}}), Lawrence {{lawrence.features}} ({{lawrence.features_standard}}). These replace the counts in the
  v27 to v31 notes, which were taken before cross-county joining.

## Completeness against utility figures
PECO reports about 13,000 miles of overhead distribution (about 21,000 km). Lines in PECO's territory here come to
{{utility_km.peco}} km ({{utility_std_km.peco}} km standard), and all of PECO's area (Bucks, Chester, Delaware,
Montgomery, Philadelphia) is processed from v36. PPL reports nearly 47,000 miles of distribution lines in
total, overhead and underground; lines in PPL's territory here come to {{utility_km.ppl}} km ({{utility_std_km.ppl}} km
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
