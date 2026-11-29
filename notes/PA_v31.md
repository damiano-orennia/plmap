## New in v31 (23 Nov 2026): Lawrence County added
Lawrence County is processed with plmap 1.1.1 (same line method as v19 to v30; 1.1.1 only fixes the check images), using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 728 road bridges (87 km) and 232 straight-line bridges (44 km), switched sides 11 times and dropped 23 duplicates. Nothing changes in the other counties.

**Lawrence note:** Lawrence is flown by PA_WesternPA_2_2019; 51 tiles on the Ohio border use Ohio's 2020 statewide survey, which is newer there. The lidar records wires well (4,242 wire lines along roads). Lawrence has 2,668 lines, of which 1,473 are standard, and 64 % of buildings are within 100 m of a line, the best coverage in this batch. New Castle is covered almost street by street (see `check_lawrence_lines.jpg`).

## From v30 (23 Nov 2026): Mercer County added
Mercer County is processed with plmap 1.1.0 and the same method as v19 to v29, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 890 road bridges (106 km) and 359 straight-line bridges (79 km), switched sides 15 times and dropped 46 duplicates. Nothing changes in the other counties.

**Mercer note:** Mercer is flown by PA_WesternPA_2019 (as Butler, Crawford and Venango). Its lidar records wires well: 8,883 wire lines along roads, the most per tile in this batch. Mercer has 3,744 lines, of which 2,051 are standard, and 54 % of buildings are within 100 m of a line, the best coverage of the counties added since v26. Sharon and Hermitage are covered almost street by street (see `check_mercer_lines.jpg`).

## From v29 (23 Nov 2026): Adams County added
Adams County is processed with plmap 1.1.0 and the same method as v19 to v28, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 999 road bridges (133 km) and 310 straight-line bridges (63 km), switched sides 25 times and dropped 101 duplicates. Nothing changes in the other counties.

**Adams note:** Adams is flown by USGS_LPC_PA_South_Central_B1_2017 (as Lebanon and Cumberland). The survey found 2,222 wire lines along roads, so more of the network comes from wire returns than in Lebanon. Adams has 2,914 lines, of which 983 are standard, and 37 % of buildings are within 100 m of a line. Gettysburg and the main roads out of it are well covered (see `check_adams_lines.jpg`). A few short low_review pieces lie along the US-15 expressway east of Gettysburg; treat those with caution.

## From v28 (23 Nov 2026): Dauphin County added
Dauphin County is processed with plmap 1.1.0 and the same method as v19 to v27, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 1,005 road bridges (124 km) and 274 straight-line bridges (49 km), switched sides 17 times and dropped 57 duplicates. Nothing changes in the other counties.

**Dauphin note:** most of the county is flown by USGS_LPC_PA_Dauphin_2016. As in Lebanon and Cumberland, the survey records fewer wire returns than most counties: 1,392 wire lines along roads, so most lines come from pole rows. Dauphin has 3,921 lines, of which 1,448 are standard, and 35 % of buildings are within 100 m of a line. Harrisburg's street grid is well covered (see `check_dauphin_lines.jpg`). A few low_review pieces follow interstate ramps near the I-81 / I-83 junction; treat those with caution.

## From v27 (22 Nov 2026): Lebanon County added
Lebanon County is processed with plmap 1.1.0 and the same method as v19 to v26, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 865 road bridges (114 km) and 277 straight-line bridges (53 km), switched sides 29 times and dropped 48 duplicates. Nothing changes in the other counties.

**Lebanon note:** the lidar (USGS_LPC_PA_South_Central_B1_2017, the same survey as Cumberland) records fewer wire returns than most counties: 494 wire lines along roads, against 2,145 in Cumberland and 7,091 in Berks. Most of Lebanon's lines come from pole rows, so 946 of its 3,143 lines are standard. Coverage is still close to Cumberland's (37 % of buildings within 100 m of a line). In Lebanon city, many short low_review pieces on side streets are pole chains; check them before use (see `check_lebanon_lines.jpg`).

## From v26 (22 Nov 2026): same lines, two data fixes
The line geometry is identical to v25: 151,893 distribution lines, 71,748 standard. Two fixes found in the engineering review:
- **Combined lines keep their combined source.** 24,555 lines merged from lidar and gap-fill pieces now show `source = "Lidar (USGS 3DEP) + gap fill"`, as Nevada does and as the v18 notes describe. Before, a packaging script relabelled them as plain `Lidar (USGS 3DEP)`. `gap_evidence` still gives their km by kind.
- **Valid JSON.** Missing OpenStreetMap names (2,847 lines) were written as `NaN`, which strict GeoJSON readers reject. They are now `null`.

Built with plmap 1.1.0. All counties, method and county notes are as in v25.

## From v25 (22 Nov 2026): Franklin County added
Franklin County is processed with the same method as v19 to v24, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 1,129 road bridges (147 km) and 365 straight-line bridges (72 km), switched sides 39 times and dropped 98 duplicates. Nothing changes in the other counties.

## From v24 (22 Nov 2026): Butler County added
Butler County is processed with the same method as v19 to v23, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). Its lidar captures wires well, with 11,415 wire lines found along roads. The method added 1,449 road bridges (186 km) and 391 straight-line bridges (69 km), switched sides 48 times and dropped 79 duplicates. Nothing changes in the other counties.

## From v23 (21 Nov 2026): Erie County added
Erie County is processed with the same method as v19 to v22, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 140 road bridges (18 km) and 184 straight-line bridges (47 km), switched sides 3 times and dropped 11 duplicates. Nothing changes in the other counties.

**Erie limitation:** the lidar over Erie (PA_WesternPA_4_2019, the same survey as Crawford) records poles but almost no wires. Only 66 wire lines were found along roads, against 3,402 in Crawford. So Erie's lines come mostly from pole rows: 3,049 lines, of which 161 are standard and the rest low_review. Coverage in Erie city is patchy, and Erie should be read as a lower-confidence county.

## From v22 (21 Nov 2026): Berks County added
Berks County is processed with the same method as v19 to v21, using filtered OpenStreetMap poles as gap evidence (no Mapillary download). The method added 1,637 road bridges (230 km) and 502 straight-line bridges (93 km), switched sides 37 times and dropped 106 duplicates. Nothing changes in the other counties.

## From v21 (21 Nov 2026): Washington County added
Washington County is processed with the same method as v19 and v20, using filtered OpenStreetMap poles as gap evidence. The method added 1,024 road bridges (137 km) and 282 straight-line bridges (44 km), switched sides 32 times and dropped 75 duplicates. Nothing changes in the other counties.

## From v20 (21 Nov 2026): McKean County added
McKean County is processed with the full v19 method: road and straight-line bridges, one feature per line, side switches, and filtered OpenStreetMap poles as gap evidence. No Mapillary poles were downloaded for McKean. In McKean the method added 422 road bridges (52 km) and 145 straight-line bridges (30 km), switched sides 14 times and dropped 34 duplicates. Nothing changes in the 29 counties from v19.

## From v19 (20 Nov 2026): utility poles as gap evidence
Utility poles from OpenStreetMap and Mapillary street-level imagery now count as evidence inside gaps:
- **Longer road bridges.** A road bridge can span up to 1.2 km when there is at least one pole every 200 m along the gap (minimum two). Without poles, the limits stay at 400 m, or 800 m with lidar support.
- **Higher confidence.** A bridge between a standard line and a low_review line becomes standard when poles confirm it.
- **Straight-line bridges** beyond 600 m between short pieces are also allowed when poles confirm them.
- `gap_evidence` states how many poles lie along the gap.
- **Poles that are not distribution evidence are ignored:** any within 40 m of an interstate or ramp (highway lighting and signs), and any within 3 m of a road centreline (median lighting).
- **Poles never create a line on their own.** A bridge always needs a detected line on both sides of the gap. We tested drawing lines from pole rows alone and left it out: in Nevada most such rows had no lidar wire evidence and were likely streetlights.

**Where poles are available.** OpenStreetMap poles are used in every county. Mapillary poles are used in the 16 counties where they were already downloaded: Beaver, Bucks, Carbon, Chester, Cumberland, Greene, Lancaster, Lehigh, Luzerne, Montgomery, Northampton, Perry, Philadelphia, Schuylkill, Venango and York. Mapillary coverage is thin outside towns and main roads, so the gain is mostly in urban and suburban counties. In Lancaster, bridge length rose about 7%, and a third more bridges are standard.

## From v18 (20 Nov 2026): longer gap fills, one feature per line, side switches
- **Road-corridor bridges (new gap fill, `gap_fill_class = "road_bridge"`).** Where a line clearly continues along one road, gaps of up to 400 m are now filled. Gaps of up to 800 m are filled where there is other lidar inside the gap. The conditions:
  - the pieces on both sides follow the same road, on the same side, within 6 m of the same distance from it;
  - the run has at least 300 m of detected line, covering at least 40% of its length;
  - the road between the two ends is fairly straight;
  - nothing on the other side of the road overlaps the gap (that would be a crossing);
  - the fill does not run beside a line that is already there;
  - it is not between two OpenStreetMap lines.

  These bridges use low_review lidar pieces too. A bridge is standard only when both ends are standard; otherwise it is low_review. `gap_evidence` gives the gap length.
- **One feature per uninterrupted line.** Lidar lines, gap fills and bridges that continue end to end are combined into one feature. They join only where exactly two ends meet and no other line touches that point; junctions and T's keep their breaks. Ends up to 8 m apart join when both pieces point at each other.
  - A combined line takes the confidence of the larger part of its length.
  - `gap_evidence` lists its km by kind, for example "lidar standard 0.84; gap fill low_review 0.21".
  - Mixed lines have `source` = "Lidar (USGS 3DEP) + gap fill" and `gap_fill_class` = "combined".
  - OpenStreetMap lines stay separate.
- **Side switches and side-by-side duplicates (rural roads only).** Where a line on one side of a road overlaps a line on the other side for 20–400 m, and the two are no more than 20 m apart, it is treated as one line that switches sides:
  - the side with more lidar evidence inside the overlap keeps it;
  - the other line is cut back, and a short crossing (`gap_fill_class = "side_switch"`) joins them into one line.

  A short line (up to 300 m) lying entirely beside a longer line, with less evidence, is dropped as a duplicate. Nothing is changed in street grids (more than three other streets within 120 m), because both sides of a town street often carry a line.

- **Straight-line bridges** (`gap_fill_class = "corridor_bridge"`). A straight line broken into collinear dashes is joined end to end, on a road or across open country. The pieces must:
  - point at each other within 10°;
  - lie within 15 m of each other's line;
  - be at least 50 m each and 200 m together.

  The gap can be up to 600 m, or up to 1 km when both pieces are at least 300 m long. No bridge is made where another line crosses the gap or already runs along it. This also joins pieces that the road-based bridge cannot, where a road changes name or splits into unnamed segments.
- **Distribution lines only.** The deliverable now holds distribution lines only. Transmission lines (OpenStreetMap `power=line`) and lidar "unknown (high conductors)" lines (10,044 in these 29 counties) are left out.
  - In the analysis they are still used, as context only: lidar lying right on a transmission line (within 20 m, was 40 m) is removed as a copy of it, so it does not show up as a false distribution line.
  - They no longer block joins, count as a nearby line, or take part in bridging, combining or side checks.

**Effect of road bridges, combining and side switches, tested on three counties:**

| County | Bridges added | Duplicates dropped | Side switches |
|---|---|---|---|
| Perry | 616 (78 km) | 46 | 24 |
| Potter | 299 (40 km) | 28 | 10 |
| Lancaster | 2,660 (367 km) | 298 | 155 |

In Perry, the number of features falls from about 3,000 to about 2,200.

## From v17 (19 Nov 2026): parallel circuits as one line, gaps filled
- **Parallel circuits become one line.** Off-road lidar lines that run side by side in one corridor (up to 20 m apart, same heading) are now drawn as one line along the corridor's centre. Before, circuits more than about 6 m apart stayed separate.
- **Gaps filled.** Breaks of up to 100 m between pieces of one road-side line (same side, same offset), and up to 120 m between collinear off-road pieces, are now bridged. Before, the limits were 50 m and 60–80 m.
- **Smoother corridor lines.** A merged off-road corridor is smoothed over about 100 m, so it no longer zig-zags between circuits.

## From v16: one continuous line per line
Earlier versions drew each 100 m stretch of a road-side line as its own feature, at its own measured distance from the road, with short gap-fill pieces in between. Along one road that gave staggered pieces a few metres apart instead of one line.

A final alignment step now runs before packaging. All 29 counties are re-packaged with it.

1. **Chain the pieces of one line.** Lidar lines and gap fills that run along the same road on the same side, within 15 m of the same offset, with gaps of 100 m or less (v16: 50 m), are treated as one line.
2. **Redraw it as one continuous feature.** The line follows the road's centreline, shifted to one offset: the length-weighted median of the pieces, with wire-detected pieces weighted more heavily than pole chains.
3. **Join onto OpenStreetMap lines.** Where the chain meets an OpenStreetMap line along the same road, the OSM line is the anchor:
   - lidar beside it is dropped as a duplicate;
   - the lidar line is drawn at the OSM line's offset, with its end placed exactly on the OSM line.
   - OSM geometry itself is never changed.
4. **Close small gaps at ends.**
   - Line ends within 8 m of each other are joined.
   - A line that stops up to 12 m short of a line ahead of it is extended to touch it (T-junctions).

5. **Drop lidar that duplicates an OSM line.** Lidar and gap-fill stretches running alongside an OSM line are removed: within 40 m of a mapped transmission line, or 15 m of a mapped distribution line, heading the same way. The mapped line already covers them, and partial lidar copies only made the map look broken. Leftover pieces shorter than 40 m are dropped too. If most of a lidar line is removed this way, the rest of it is removed too.
   - A lidar line on the **other side of a road** from the OSM line is kept only if it is at least 300 m long, because a line on each side of a wide road is two lines.
   - A shorter lidar line running alongside a longer OSM line, on either side of the road, is removed: next to the mapped line it adds nothing and only looks broken.
6. **Redraw dashed off-road lines as one line.** Off-road lidar dashes and the gap fills between them that run along one corridor (within 20 m of each other, same heading; v16: 6 m) are redrawn as one smooth line. Breaks longer than 120 m stay.
   - Collinear off-road pieces up to 120 m apart are joined end to end.
7. **Join lines across county boundaries.** Line ends near a county boundary that are within 15 m of another county's line are joined.

**What changes for you:**
- **Fewer, longer features.** In Westmoreland, for example, 28,700 lidar and gap-fill pieces became 11,200 features, and 20,300 pieces were merged into 2,700 continuous lines.
- **Total length is about 1% lower.** This is overlap between staggered pieces that is no longer double-counted.
- **New field: `merged_parts`.** It records how many original pieces each merged line came from. Merged lines have IDs ending `-LN-nnnnn`.
- **`lidar_kind` on a merged line** is the kind that makes up most of its length.
- **Off-road lines** are redrawn only where dashes along one corridor were merged (step 6); single off-road lines keep their shape.

**Known limits:**
- A genuinely separate line that runs within 40 m of a mapped transmission line, such as a second corridor right beside it, is removed along with the true duplicates.
- Bent off-road corridors are joined end to end rather than redrawn, so a few can still show small kinks.

**Gap fills inside a merged line.** In the totals table, gap fills fall from about 1,370 km to under 100 km. They have not been lost: most of them sit inside a merged line, which takes that line's `lidar_kind`. The few that remain stand on their own.
