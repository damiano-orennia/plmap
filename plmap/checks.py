"""County checks on the packaged state file: catch counties whose lines are far weaker than their neighbours' or
cover only part of the county, before a release goes out.

Why: York shipped for weeks with lines only along its edge (87 % of its tiles have no lidar in the 3DEP EPT bucket),
and Lycoming / Erie rest almost entirely on pole chains. Nothing in the build flagged them.

Per county (measured from the final GeoJSON and the county's plan and buildings):
  tile_lidar_share      tiles with lidar / tiles with at least one building (so open water, e.g. Erie's half of
                        Lake Erie, does not count as missing lidar)
  built_cell_share      2 km cells with at least 50 buildings that contain a standard line / all such cells
                        (catches a county where tiles were read but produced lines in one part only)
  std_km_per_km2        standard km per km2 of county land area (Census AREALAND)
  bldg_cov              share of buildings within 100 m of a line (from the summary CSV)
  pole_chain_share      share of the county's features that are pole chains
Each ratio metric is compared with the median of the processed neighbouring counties (the state median when fewer
than two neighbours are processed). A county FAILS when tile_lidar_share < checks.min_tile_lidar_share or any ratio
metric is below checks.min_ratio x the reference. A failing county can ship only if config checks.acknowledged has a
note for it; the note goes into the README.
"""
import collections
import json
import logging
import os

import numpy as np
import pandas as pd
import shapely
from shapely.geometry import shape

from . import inputs
from .geo import tf, transform

log = logging.getLogger("plmap")
CELL = 2000.0
RATIO = ["built_cell_share", "std_km_per_km2", "bldg_cov"]


def land_km2(cfg):
    """County land area (km2) by county key, from TIGERweb AREALAND; cached in <workdir>/<STATE>/inputs/."""
    import os
    import re

    import requests
    fn = cfg.path("inputs", "county_land_area.json")
    if not os.path.exists(fn):
        url = ("https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/1/query"
               f"?where=STATE%3D%27{cfg.state_fips}%27&outFields=BASENAME,AREALAND&returnGeometry=false&f=json")
        d = requests.get(url, timeout=300).json()
        json.dump({re.sub(r"[^a-z0-9]+", "_", f["attributes"]["BASENAME"].lower()).strip("_"): f["attributes"]["AREALAND"] / 1e6
                   for f in d["features"]}, open(fn, "w"))
    return json.load(open(fn))


def county_metrics(cfg, ctys, feats, summary):
    T = tf(4326, 5070).transform
    P = {c["key"]: transform(T, c["geom"]) for c in ctys}
    std = collections.defaultdict(list); n = collections.Counter(); pole = collections.Counter()
    for f in feats:
        p = f["properties"]; k = p.get("county"); n[k] += 1; pole[k] += p.get("lidar_kind") == "road_side_poles"
        if p.get("confidence") == "standard":
            std[k].append(transform(T, shape(f["geometry"])))
    S = summary.set_index("county") if len(summary) else pd.DataFrame()
    try:
        land = land_km2(cfg)
    except Exception as e:      # offline: fall back to the polygon area (includes water)
        log.warning("county land area unavailable (%r); using polygon area", e); land = {}
    rows = []
    bc = (cfg.get("base") or {}).get("checks")
    base_ck = pd.read_csv(bc).set_index("county") if bc and os.path.exists(bc) else pd.DataFrame()
    for c in ctys:
        k = c["key"]; poly = P[k]; area = land.get(k) or poly.area / 1e6
        if not os.path.exists(cfg.cdir(k, "plan.json")) and k in base_ck.index:
            # county from a frozen base release (package.base_counties): its tiles and buildings are not on disk, so the
            # lidar tile share and built-up cells come from that release's checks; density and pole share are recomputed.
            b = base_ck.loc[k]
            rows.append(dict(county=k, land_km2=round(area, 1), tile_lidar_share=float(b.tile_lidar_share),
                             built_cells=int(b.built_cells), built_cell_share=None if pd.isna(b.built_cell_share) else float(b.built_cell_share),
                             std_km_per_km2=round(sum(g.length for g in std[k]) / 1000 / area, 3),
                             bldg_cov=float(S.loc[k, "bldg_within100m_with_fills"]) if k in S.index else None,
                             pole_chain_share=round(pole[k] / max(n[k], 1), 3)))
            continue
        plan = json.load(open(cfg.cdir(k, "plan.json"))); have = {(p[0], p[1]) for p in plan}
        B = inputs.buildings(cfg, c)
        St = cfg.tile_size_m
        bt = set(zip((B.x.values // St).astype(int), (B.y.values // St).astype(int))) if len(B) else set()
        cells = 0; hit = 0
        if len(B):
            bx, by = tf(c["epsg"], 5070).transform(B.x.values, B.y.values)
            ij = collections.Counter(zip((np.asarray(bx) // CELL).astype(int), (np.asarray(by) // CELL).astype(int)))
            built = [ij_ for ij_, m in ij.items() if m >= 50]
            cells = len(built)
            if built and std[k]:
                boxes = [shapely.box(i * CELL, j * CELL, (i + 1) * CELL, (j + 1) * CELL) for i, j in built]
                tree = shapely.STRtree(std[k])
                hit = sum(1 for b in boxes if len(tree.query(b, predicate="intersects")))
        rows.append(dict(county=k, land_km2=round(area, 1),
                         tile_lidar_share=round(len(bt & have) / max(len(bt), 1), 3),
                         built_cells=cells, built_cell_share=round(hit / cells, 3) if cells else None,
                         std_km_per_km2=round(sum(g.length for g in std[k]) / 1000 / area, 3),
                         bldg_cov=float(S.loc[k, "bldg_within100m_with_fills"]) if k in S.index else None,
                         pole_chain_share=round(pole[k] / max(n[k], 1), 3)))
    M = pd.DataFrame(rows).set_index("county")
    # neighbours: processed counties that touch
    keys = list(P); tree = shapely.STRtree([P[k] for k in keys])
    nb = {k: [keys[j] for j in tree.query(P[k].buffer(200), predicate="intersects") if keys[j] != k] for k in keys}
    return M, nb


def run(cfg, ctys, feats, summary, out_csv=None):
    """Returns (table, failures) where failures = {county: [reasons]} for counties without an acknowledgement note."""
    ch = cfg.get("checks") or {}; mr = ch.get("min_ratio", 0.4); mt = ch.get("min_tile_lidar_share", 0.9)
    ack = ch.get("acknowledged") or {}
    M, nb = county_metrics(cfg, ctys, feats, summary)
    reasons = {}
    for k in M.index:
        ref_k = [x for x in nb[k] if x in M.index]
        ref = M.loc[ref_k, RATIO].median() if len(ref_k) >= 2 else M[RATIO].median()
        r = []
        if M.loc[k, "tile_lidar_share"] < mt:
            r.append(f"only {100 * M.loc[k, 'tile_lidar_share']:.0f}% of tiles have lidar")
        for m in RATIO:
            v, rv = M.loc[k, m], ref[m]
            if v is not None and rv and not pd.isna(rv) and not pd.isna(v) and v < mr * rv:
                r.append(f"{m} {v:.3g} vs {rv:.3g} ({'neighbours' if len(ref_k) >= 2 else 'state'})")
            M.loc[k, f"{m}_ref"] = round(float(rv), 3) if not pd.isna(rv) else None
        M.loc[k, "neighbours"] = ";".join(sorted(ref_k))
        M.loc[k, "flags"] = "; ".join(r)
        M.loc[k, "status"] = ("pass" if not r else ("acknowledged" if k in ack else "FAIL"))
        M.loc[k, "note"] = ack.get(k, "")
        if r:
            reasons[k] = r
    fails = {k: v for k, v in reasons.items() if k not in ack}
    if out_csv:
        M.reset_index().to_csv(out_csv, index=False)
    for k, v in reasons.items():
        log.warning("county check %s %s: %s", "acknowledged" if k in ack else "FAILED", k, "; ".join(v))
    return M.reset_index(), fails


def coverage_image(cfg, cty, feats, out):
    """County map: 600 m tiles with lidar (grey) and without (red), standard lines (black), low_review (orange)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection, PatchCollection
    from matplotlib.patches import Rectangle
    k = cty["key"]; S = cfg.tile_size_m; T = tf(cty["epsg"], 5070).transform; Tw = tf(4326, 5070).transform
    plan = json.load(open(cfg.cdir(k, "plan.json"))); have = {(p[0], p[1]) for p in plan}
    from .plan import county_tiles
    allt, _ = county_tiles(cfg, cty)
    fig, ax = plt.subplots(figsize=(9, 9), dpi=130)
    for ok, col in ((True, "#d9d9d9"), (False, "#f4a3a3")):
        rects = []
        for tx, ty in allt:
            if ((tx, ty) in have) == ok:
                xs, ys = T([tx * S, (tx + 1) * S], [ty * S, (ty + 1) * S])
                rects.append(Rectangle((min(xs), min(ys)), abs(xs[1] - xs[0]), abs(ys[1] - ys[0])))
        ax.add_collection(PatchCollection(rects, facecolor=col, edgecolor=col, linewidth=0.8))
    for conf, col, lw in (("low_review", "#e08a00", 0.4), ("standard", "black", 0.6)):
        segs = []
        for f in feats:
            p = f["properties"]
            if p.get("county") == k and p.get("confidence") == conf:
                for part in transform(Tw, shape(f["geometry"])).geoms:
                    segs.append(np.array(part.coords))
        ax.add_collection(LineCollection(segs, colors=col, linewidths=lw))
    b = transform(Tw, cty["geom"]).boundary
    for part in getattr(b, "geoms", [b]):
        x, y = part.xy; ax.plot(x, y, color="#333", lw=1)
    ax.set_aspect("equal"); ax.autoscale_view(); ax.set_xticks([]); ax.set_yticks([])
    n_no = len(allt) - len(have & set(allt))
    ax.set_title(f"{cty['name']}: lidar tiles (grey) / no lidar in the public bucket (red, {n_no} of {len(allt)}); "
                 "standard lines black, low_review orange", fontsize=8)
    fig.tight_layout(); fig.savefig(out); plt.close(fig)
    return out
