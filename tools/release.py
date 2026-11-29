"""Build a delivery zip for a state: package the finished counties, write a README with totals, add check images.

usage:
  python tools/release.py -c config/PA.yaml --version v26 --notes notes/PA_v26.md [--images DIR] [--done done.txt]

  --notes   markdown for the "what's new / county notes" part of the README (state-specific; see notes/ for examples).
            Write figures as tokens, e.g. {{lawrence.features}} or {{lawrence.bldg_cov_pct}}: they are filled from the
            final GeoJSON and summary, so the README cannot disagree with the data. Per county: features,
            features_standard, bldg_cov_pct, lidar_std_km, dangling_pct, pole_chain_pct, std_km_per_km2,
            tile_lidar_pct. Per utility (name contains the word): {{utility_km.peco}}, {{utility_std_km.peco}}.
  --images  folder of check images: check_<county>_lines.jpg is REQUIRED for every county (python -m plmap view)
  --done    file with one county key per line: package only these (default: every county with finished lines)

The build fails (exit 1) when a county has no check image, when a county fails the county checks (plmap/checks.py)
without a note in config checks.acknowledged, or when a notes token is unknown.

Writes <workdir>/<STATE>/release/<version>/ and <workdir>/<STATE>/release/<STATE>_power_lines_<N>_counties_<version>.zip.
The GeoJSON holds distribution lines only (output.distribution_only, default true). Every feature is a
MultiLineString in WGS84; the script checks that before zipping.
"""
import argparse
import functools
import glob
import json
import logging
import os
import shutil
import sys
import zipfile

import pandas as pd
from shapely.geometry import shape

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from plmap import checks, config, inputs, package  # noqa: E402
from plmap.geo import tf, transform  # noqa: E402

README = """# {state_name} power lines: {N} counties ({ver})

**Confidential:** internal Orennia work product.

`{state}_power_lines.geojson` holds {nfeat} distribution lines (`power_type` = `distribution` or `distribution (inferred)`).
Every feature is a MultiLineString in WGS84.

{notes}

**Counties ({N}):** {names}.

## Totals (km)
| | Standard | Low_review |
|---|---|---|
| Lidar line, wire-detected | {ws} | {wr} |
| Lidar line, pole chains | {ps} | {pr} |
| Gap fills (incl. bridges) | {gs} | {gr} |
| Combined lines (lidar + gap fills in one feature) | {cs} | {cr} |
| Mapped (OpenStreetMap) distribution | {ms} | |

## Per county
{table}
## County checks
Every county is compared with its processed neighbours (`{state}_county_checks.csv`). Counties below are far weaker
than their neighbours or lack lidar over part of their area; they ship with these notes.

{checks}
## Network
Line ends are snapped onto the line they meet (within 5 m in any direction, 25 m roughly ahead, or 60 m straight
ahead between standard lines), and the lines are split at junctions into a node/edge table. `network_id` on each
feature is its connected group (1 = largest) and `network_km` that group's length.

| | All lines | Standard only |
|---|---|---|
| Line ends with no other line within 5 m | {dang_all} | {dang_std} |
| Share of km in groups under 1 km | {lt1_all} | {lt1_std} |
| Largest connected group (km) | {big_all} | {big_std} |

Many dangling ends are real (every lateral ends somewhere); the rest are gaps the lidar did not see. Most of the
fragmentation is in short `low_review` pole chains; the standard network is much more connected.

## How lines are found
1. **Wire-detected lidar lines** (`lidar_kind` = `road_side` or `off_road`): returns from the wires themselves.
2. **Pole chains** (`lidar_kind = road_side_poles`): pole-height returns (5-16 m) at a steady distance from a road, where the
   survey caught poles and crossarms but few wire returns. `standard` only within at least 300 m of connected line.
3. **Gap fills and bridges**: short fills with weak lidar evidence, road-corridor bridges (up to 400 m, 800 m with lidar inside
   the gap, 1.2 km when utility poles confirm it), straight-line bridges, and side switches.
4. **One feature per line**: pieces that continue end to end with nothing else touching are one feature
   (`source` lists what it is made of, e.g. `Lidar (USGS 3DEP) + gap fill`; `gap_evidence` gives km by kind).

## Accuracy and caveats
- Spot checks over NAIP: about 10-12 of 12 wire-detected lines genuine; pole chains about 8-10 of 12 (streetlights in
  newer subdivisions with buried service are the main false positive: filter `lidar_kind != 'road_side_poles'` for a
  stricter network).
- **Undercount**: lidar sees only part of the network and nothing where lines are buried. A missing line is not proof
  that none exists. Lidar dates from the survey year (see the summary CSV).
- Telecom-only pole lines can look like power lines, especially as pole chains.

## Filter by `confidence`
- `standard` ({nstd} features): the network.
- `low_review` ({nlow} features): short pole chains, pole-only gap fills, urban-borderline lines; review before use.

## Files
| File | What it is |
|---|---|
| `{state}_power_lines.geojson` | All lines, distribution only (about {size} MB). |
| `{state}_summary_by_county.csv` | Per county: km by kind, building coverage, connectivity, lidar surveys used. |
| `{state}_county_checks.csv` | Per county: lidar tile share, built-up area reached, density vs neighbours, pass / acknowledged. |
| `{state}_network_nodes.csv` | Network nodes (line ends and junctions): lon, lat, degree, network_id. |
| `{state}_network_edges.csv` | Network edges: line_id, part, start_m / end_m along that part (EPSG:5070 m), from/to node, network_id. |
| `{state}_km_by_utility.csv` | km (all, standard) per electric utility (HIFLD retail service territories). |
| `check_<county>_coverage.png` | For counties flagged by the checks: tiles with and without lidar, and the lines. |
| `*.jpg` | Check images over NAIP aerial photos. |

Field definitions: `docs/OUTPUT_SCHEMA.md` in the plmap package.

Sources: USGS 3DEP lidar; USDA NAIP via Microsoft Planetary Computer; Microsoft Building Footprints; US Census TIGER/Line;
Mapillary (CC BY-SA) where used; Overture Maps Foundation (OpenStreetMap data, ODbL).
"""


log = logging.getLogger("plmap")


def _num(row, name):
    """Column `name` of a summary row as a number; missing or NaN -> 0."""
    v = getattr(row, name, 0)
    return 0 if pd.isna(v) else v


def _pct(v):
    """0.42 -> '42%'; None / NaN -> ''."""
    return "" if v is None or pd.isna(v) else f"{100 * v:.0f}%"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-c", "--config", required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--notes", default=None)
    ap.add_argument("--images", default=None)
    ap.add_argument("--done", default=None)
    ap.add_argument("--state-name", default=None, help="e.g. Pennsylvania (default: the USPS code)")
    a = ap.parse_args()
    cfg = config.load(a.config)
    if a.done:
        cfg["counties"] = [c for c in open(a.done).read().split() if not c.startswith("#")]
    ctys = [c for c in inputs.selected_counties(cfg) if package.is_finished(cfg, c["key"])]
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    package.package(cfg, ctys)

    st = cfg.state
    src = cfg.path("output", f"{st}_power_lines.geojson")
    out = cfg.path("release", a.version, "x")[:-2]
    os.makedirs(out, exist_ok=True)
    for f in (src, cfg.path("output", f"{st}_summary_by_county.csv"), cfg.path("output", f"{st}_network_nodes.csv"),
              cfg.path("output", f"{st}_network_edges.csv"), cfg.path("output", f"{st}_km_by_utility.csv")):
        if os.path.exists(f):
            shutil.copy(f, out)
    F = json.load(open(src))["features"]
    assert {f["geometry"]["type"] for f in F} <= {"MultiLineString"}
    assert all(package.is_distribution(f["properties"]) for f in F), "non-distribution line in the deliverable"
    package.validate_ids(F)

    T = tf(4326, 5070).transform
    km = {}
    for f in F:
        p = f["properties"]; s = str(p.get("source") or ""); std = p.get("confidence") == "standard"
        if s.startswith("OpenStreetMap"):
            k = "m"
        elif p.get("gap_fill_class") == "combined" or "+" in s:
            k = "c"
        elif s == "Gap fill":
            k = "g"
        elif p.get("lidar_kind") == "road_side_poles":
            k = "p"
        else:
            k = "w"
        k += "s" if std else "r"
        km[k] = km.get(k, 0.0) + transform(T, shape(f["geometry"])).length / 1000
    S = pd.read_csv(cfg.path("output", f"{st}_summary_by_county.csv"))
    rows = ("| County | Lines | Standard | Lidar std (km) | Gap fill std (km) | Combined std (km) | Buildings within 100 m of a line "
            "| Line ends dangling | km in groups of 1 km+ |\n|---|---|---|---|---|---|---|---|---|\n")
    for r in S.sort_values("county").itertuples():
        g = functools.partial(_num, r)
        rows += (f"| {r.county.replace('_', ' ').title()} | {int(g('features')):,} | {int(g('features_standard')):,} | {g('lidar_standard_km'):,.0f} | "
                 f"{g('gap_fill_standard_km'):,.0f} | {g('combined_standard_km'):,.0f} | {100 * g('bldg_within100m_with_fills'):.0f}% "
                 f"| {100 * g('dangling_end_share'):.0f}% | {100 * g('km_in_groups_ge_1km_share'):.0f}% |\n")
    n = {"standard": sum(f["properties"].get("confidence") == "standard" for f in F)}
    fmt = lambda k: f"{km.get(k, 0):,.0f}"  # noqa: E731
    errors = []
    # check images: one per county
    imgs = {os.path.basename(f) for f in glob.glob(os.path.join(a.images, "*.jpg"))} if a.images else set()
    miss = [c["key"] for c in ctys if f"check_{c['key']}_lines.jpg" not in imgs]
    if miss:
        errors.append(f"no check image (check_<county>_lines.jpg) for: {', '.join(miss)}")
    # county checks
    C, fails = checks.run(cfg, ctys, F, S, os.path.join(out, f"{st}_county_checks.csv"))
    for k, r in fails.items():
        errors.append(f"county check failed for {k}: {'; '.join(r)} (fix it, or add a note under checks.acknowledged)")
    flagged = C[C.status != "pass"].sort_values("county")
    ck = "| County | Lidar tiles | Built-up cells reached | Std km/km² (neighbours) | Buildings within 100 m (neighbours) | Pole chains | Note |\n|---|---|---|---|---|---|---|\n"
    for r in flagged.itertuples():
        ck += (f"| {r.county.replace('_', ' ').title()} | {_pct(r.tile_lidar_share)} | {_pct(r.built_cell_share)} | {r.std_km_per_km2:.3f} ({r.std_km_per_km2_ref:.3f}) "
               f"| {_pct(r.bldg_cov)} ({_pct(r.bldg_cov_ref)}) | {_pct(r.pole_chain_share)} | {r.note} |\n")
        if not r.note:
            continue
        try:
            cty = next(c for c in ctys if c["key"] == r.county)
            checks.coverage_image(cfg, cty, F, os.path.join(out, f"check_{r.county}_coverage.png"))
        except Exception as e:  # an image must not hide the check result
            log.warning("coverage image for %s failed: %r", r.county, e)
    if not len(flagged):
        ck = "All counties pass.\n"
    # network figures, from the final file
    def net(only_std):
        from plmap import network
        G = [transform(T, shape(f["geometry"])) for f in F if not only_std or f["properties"].get("confidence") == "standard"]
        d, s1, big = network.connectivity(G)
        return f"{100 * d:.0f}%", f"{100 * s1:.0f}%", f"{big:,.0f}"
    na, ns = net(False), net(True)
    # notes tokens: {{county.metric}}
    import re
    vals = {}
    for r in S.itertuples():
        d = vals.setdefault(r.county, {})
        d.update(features=f"{int(r.features):,}", features_standard=f"{int(r.features_standard):,}",
                 bldg_cov_pct=f"{100 * r.bldg_within100m_with_fills:.0f}%", lidar_std_km=f"{r.lidar_standard_km:,.0f}",
                 dangling_pct=f"{100 * r.dangling_end_share:.0f}%")
    for r in C.itertuples():
        vals.setdefault(r.county, {}).update(pole_chain_pct=f"{100 * r.pole_chain_share:.0f}%", std_km_per_km2=f"{r.std_km_per_km2:.3f}",
                                             tile_lidar_pct=f"{100 * r.tile_lidar_share:.0f}%")
    uf = cfg.path("output", f"{st}_km_by_utility.csv")
    if os.path.exists(uf):     # {{utility_km.peco}}: km of lines in utilities whose name contains "peco"
        U = pd.read_csv(uf)
        for word in set(re.findall(r"\{\{utility_(?:std_)?km\.([a-z0-9_]+)\}\}", open(a.notes).read() if a.notes else "")):
            m = U[U.utility.str.lower().str.contains(word.replace("_", " "), regex=False)]
            vals.setdefault("utility_km", {})[word] = f"{m.km.sum():,.0f}"
            vals.setdefault("utility_std_km", {})[word] = f"{m.standard_km.sum():,.0f}"
    notes = open(a.notes).read() if a.notes else ""

    def tok(m):
        c, k = m.group(1), m.group(2)
        if c not in vals or k not in vals[c]:
            errors.append(f"unknown notes token {{{{{c}.{k}}}}}"); return m.group(0)
        return vals[c][k]
    notes = re.sub(r"\{\{([a-z0-9_]+)\.([a-z0-9_]+)\}\}", tok, notes)
    if errors:
        for e in errors:
            print("ERROR:", e, file=sys.stderr)
        sys.exit(1)
    txt = README.format(state=st, state_name=a.state_name or st, ver=a.version, N=len(ctys), nfeat=f"{len(F):,}",
                        notes=notes, names=", ".join(sorted(c["name"] for c in ctys)), checks=ck,
                        dang_all=na[0], dang_std=ns[0], lt1_all=na[1], lt1_std=ns[1], big_all=na[2], big_std=ns[2],
                        ws=fmt("ws"), wr=fmt("wr"), ps=fmt("ps"), pr=fmt("pr"), gs=fmt("gs"), gr=fmt("gr"), cs=fmt("cs"), cr=fmt("cr"),
                        ms=fmt("ms"), table=rows, nstd=f"{n['standard']:,}", nlow=f"{len(F) - n['standard']:,}",
                        size=f"{os.path.getsize(src) / 1e6:.0f}")
    open(os.path.join(out, "README.md"), "w").write(txt)
    for f in glob.glob(os.path.join(a.images, "*.jpg")) if a.images else []:
        shutil.copy(f, out)
    for f in glob.glob(os.path.join(a.images, "check_*_coverage.png")) if a.images else []:
        if not os.path.exists(os.path.join(out, os.path.basename(f))):   # base-release counties: keep their earlier image
            shutil.copy(f, out)
    z = cfg.path("release", f"{st}_power_lines_{len(ctys)}_counties_{a.version}.zip")
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for f in sorted(os.listdir(out)):
            zf.write(os.path.join(out, f), f)
    print(z, f"{len(F):,} lines,", f"{n['standard']:,} standard")


if __name__ == "__main__":
    main()
