"""Which lidar dataset covers which tile, and which tiles to process.

Datasets come from the USGS 3DEP EPT index (one polygon per survey). For each county the candidate
surveys are ranked newest first; each 600 m tile gets the newest survey that covers most of it.
"""
import json
import logging
import os
import re

import numpy as np
import requests
import shapely
from shapely.geometry import shape

from . import ept, inputs
from .geo import tf, transform

log = logging.getLogger("plmap")
CELL = 50


def survey_year(name):
    m = re.findall(r"(?:19|20)\d\d", name)
    if m:
        return int(m[-1])
    m = re.search(r"_[A-Z](\d\d)$", name)        # e.g. NV_ClarkCo_1_B22 -> 2022
    return 2000 + int(m.group(1)) if m else 0


def lidar_index(cfg):
    fn = cfg.path("inputs", "usgs_lidar_index.geojson")
    if not os.path.exists(fn):
        r = requests.get(cfg.lidar["index_url"], timeout=300); r.raise_for_status()
        open(fn, "w").write(r.text)
    out = []
    for f in json.load(open(fn))["features"]:
        g = shape(f["geometry"]); p = f["properties"]
        area = transform(tf(4326, 6933).transform, g).area     # equal-area, m2
        out.append(dict(name=p["name"], geom=g, count=p.get("count", 0), year=survey_year(p["name"]),
                        density=p.get("count", 0) / max(area, 1)))
    return out


def candidates(cfg, cty, poly_wgs):
    if cfg.lidar["datasets"] != "auto":
        idx = {d["name"]: d for d in lidar_index(cfg)}
        return [idx[n] for n in cfg.lidar["datasets"] if n in idx]
    c = [d for d in lidar_index(cfg) if d["geom"].intersects(poly_wgs)
         and d["year"] >= cfg.lidar["min_year"] and d["name"] not in cfg.lidar["exclude"]]
    return sorted(c, key=lambda d: (-d["year"], -d["density"]))


def _boxes_from_hierarchy(ds, bb3857, target=1200.0):
    """Fallback when a survey has no ept-sources/list.json: occupied octree nodes of about `target` m."""
    m = ept.meta(ds); b = m["bounds"]; size = b[3] - b[0]
    depth = max(0, int(np.ceil(np.log2(size / target))))
    out = []
    for k in ept.nodes(ds, bb3857, maxdepth=depth):
        d, x, y, z = map(int, k.split("-"))
        if d == depth:
            s = size / 2 ** d; out.append([b[0] + x * s, b[1] + y * s, 0, b[0] + (x + 1) * s, b[1] + (y + 1) * s, 0])
    return [{"bounds": v} for v in out]


def coverage_grid(ds, bb, epsg):
    """Boolean 50 m grid over UTM bbox: True where a source tile of the survey exists."""
    nx = int((bb[2] - bb[0]) / CELL) + 1; ny = int((bb[3] - bb[1]) / CELL) + 1
    G = np.zeros((ny, nx), bool); t = tf(3857, epsg)
    try:
        src = ept.source_tiles(ds)
    except Exception:
        ti = tf(epsg, 3857); xs, ys = ti.transform([bb[0], bb[2], bb[0], bb[2]], [bb[1], bb[1], bb[3], bb[3]])
        src = _boxes_from_hierarchy(ds, (min(xs), min(ys), max(xs), max(ys)))
    for s in src:
        if s.get("points", 1) == 0 or "bounds" not in s:
            continue
        b = s["bounds"]
        xs, ys = t.transform([b[0], b[3], b[0], b[3]], [b[1], b[1], b[4], b[4]])
        i0 = int((min(xs) - bb[0]) / CELL); i1 = int((max(xs) - bb[0]) / CELL)
        j0 = int((min(ys) - bb[1]) / CELL); j1 = int((max(ys) - bb[1]) / CELL)
        if i1 < 0 or j1 < 0 or i0 >= nx or j0 >= ny:
            continue
        G[max(j0, 0):min(j1, ny - 1) + 1, max(i0, 0):min(i1, nx - 1) + 1] = True
    return G


def county_tiles(cfg, cty):
    S = cfg.tile_size_m; area = inputs.county_area(cfg, cty)
    x0, y0, x1, y1 = area.bounds
    tl = []
    for i in range(int(x0 // S), int(x1 // S) + 1):
        bxs = shapely.box(i * S, np.arange(int(y0 // S), int(y1 // S) + 1) * S, (i + 1) * S, (np.arange(int(y0 // S), int(y1 // S) + 1) + 1) * S)
        hit = shapely.intersects(bxs, area)
        tl += [(i, int(y0 // S) + k) for k in np.flatnonzero(hit)]
    return tl, area


def populated_tiles(cfg, cty):
    S = cfg.tile_size_m
    B = inputs.buildings(cfg, cty)
    t = set(zip((B.x // S).astype(int), (B.y // S).astype(int)))
    feats, _ = inputs.osm_county(cfg, cty)
    T = tf(4326, cty["epsg"]).transform
    for f in feats:
        if f["properties"]["osm_power"] == "line":
            continue
        g = transform(T, shape(f["geometry"]))
        for ls in getattr(g, "geoms", [g]):
            for d in np.arange(0, ls.length + 1, 100):
                x, y = ls.interpolate(d).coords[0]; t.add((int(x // S), int(y // S)))
    for _, g in inputs.extra_lines(cfg, cty):
        for ls in getattr(g, "geoms", [g]):
            for d in np.arange(0, ls.length + 1, 100):
                x, y = ls.interpolate(d).coords[0]; t.add((int(x // S), int(y // S)))
    return t


def build_plan(cfg, cty, extra_tiles=None):
    """Write <county>/plan.json = [[tx, ty, dataset], ...] and <county>/lidar_cov.npz. Returns plan."""
    S = cfg.tile_size_m
    allt, area = county_tiles(cfg, cty)
    want = set(allt) if cfg.tile_selection == "all" else (populated_tiles(cfg, cty) & set(allt))
    if extra_tiles:
        want |= set(extra_tiles)
    a = np.array(sorted(want)) * S
    bb = (a[:, 0].min() - S, a[:, 1].min() - S, a[:, 0].max() + 2 * S, a[:, 1].max() + 2 * S)
    poly_wgs = transform(tf(cty["epsg"], 4326).transform, area)
    cands = candidates(cfg, cty, poly_wgs)
    grids = {}
    for d in cands:
        try:
            G = coverage_grid(d["name"], bb, cty["epsg"])
            if G.any():
                grids[d["name"]] = G
                log.info("%s: %s (%d) covers %.0f%% of bbox", cty["key"], d["name"], d["year"], 100 * G.mean())
        except Exception as e:
            log.warning("%s: coverage of %s failed: %r", cty["key"], d["name"], e)
    order = [d["name"] for d in cands if d["name"] in grids]
    dens = {d["name"]: d["density"] for d in cands}
    plan, nolidar = [], 0
    mc = cfg.lidar["min_tile_coverage"]; k = S // CELL
    for tx, ty in sorted(want):
        j0 = int((ty * S - bb[1]) / CELL); i0 = int((tx * S - bb[0]) / CELL)
        fr = {n: grids[n][j0:j0 + k, i0:i0 + k].mean() for n in order}
        best = next((n for n in order if fr[n] >= 0.7), None) or max(order, key=lambda n: fr[n], default=None)
        if best and fr[best] >= mc:
            plan.append([int(tx), int(ty), best, bool(dens[best] > 25)])
        else:
            nolidar += 1
    nx = int((bb[2] - bb[0]) / CELL) + 1; ny = int((bb[3] - bb[1]) / CELL) + 1
    cov = np.zeros((ny, nx), bool)
    for n in set(p[2] for p in plan):
        cov |= grids[n]
    # second source: Planetary Computer COPC mirrors and local LAZ folders, for tiles the EPT bucket does not cover.
    # A local_laz entry with `prefer: true` (e.g. a newer survey downloaded from the TNM site) is used ahead of the EPT
    # surveys wherever it covers a tile.
    pcs = (cfg.lidar.get("planetary_computer") or []) + [dict(d, match="local:" + d.get("name", "laz")) for d in (cfg.lidar.get("local_laz") or [])]
    pcs = sorted(pcs, key=lambda d: not d.get("prefer"))
    if pcs and (nolidar or any(d.get("prefer") for d in pcs)):
        from . import copc
        pref = [d for d in pcs if d.get("prefer")]
        if pref:      # let preferred sources claim every wanted tile; EPT keeps the tiles they do not cover
            ept_plan = {(p[0], p[1]): p for p in plan}; plan = []
        done = {(p[0], p[1]) for p in plan}
        left = [t for t in sorted(want) if t not in done]
        T = tf(4326, cty["epsg"]).transform
        for src in pcs:
            its = ([(p, p, g) for p, g in copc.local_index(src["local_dir"]) if g.intersects(poly_wgs)] if src.get("local_dir")
                   else copc.items(poly_wgs.bounds, src["match"]))
            if not its:
                log.warning("%s: no Planetary Computer items match %s", cty["key"], src["match"]); continue
            geoms = [transform(T, g) for _, _, g in its]; tree = shapely.STRtree(geoms)
            for g in geoms:
                x0, y0, x1, y1 = g.bounds
                cov[max(int((y0 - bb[1]) / CELL), 0):max(int((y1 - bb[1]) / CELL) + 1, 0), max(int((x0 - bb[0]) / CELL), 0):max(int((x1 - bb[0]) / CELL) + 1, 0)] = True
            still = []
            for tx, ty in left:
                tb = shapely.box(tx * S, ty * S, (tx + 1) * S, (ty + 1) * S)
                hit = [j for j in tree.query(tb) if geoms[j].intersects(tb)]
                if hit and sum(geoms[j].intersection(tb).area for j in hit) / tb.area >= mc:
                    plan.append([int(tx), int(ty), "pc:" + src["match"], False, [its[j][1] for j in hit]])
                else:
                    still.append((tx, ty))
            log.info("%s: %s covers %d more tiles", cty["key"], src["match"], len(left) - len(still))
            order.append("pc:" + src["match"]); left = still
            if src.get("prefer") and src is pref[-1]:     # after the preferred sources: EPT for the rest
                back = [ept_plan[t] for t in left if t in ept_plan]; plan += back
                left = [t for t in left if t not in ept_plan]
        nolidar = len(left)
    np.savez_compressed(cfg.cdir(cty["key"], "lidar_cov.npz"), bb=np.array(bb), cov=cov)
    json.dump(plan, open(cfg.cdir(cty["key"], "plan.json"), "w"))
    json.dump(dict(tiles_in_county=len(allt), tiles_selected=len(want), tiles_with_lidar=len(plan), tiles_no_lidar=nolidar,
                   datasets={n: sum(1 for p in plan if p[2] == n) for n in order}),
              open(cfg.cdir(cty["key"], "plan_summary.json"), "w"), indent=1)
    log.info("%s plan: %d tiles selected, %d with lidar, %d without", cty["key"], len(want), len(plan), nolidar)
    return plan


def load_cov(cfg, cty):
    z = np.load(cfg.cdir(cty["key"], "lidar_cov.npz"))
    return z["bb"], z["cov"]
