"""County-level line building from tile outputs.

finalize(): scores every 100 m road piece on both sides, keeps strong sides as offset road-side lines,
            adds pole-chain road sides (regular tall returns at one offset, for surveys where thin
            distribution wires return few points but poles and crossarms do),
            keeps strong Hough lines away from roads (off-road), and scores mapped lines (OSM + extra).
dedupe():   removes duplicate detections (both road sides, overlapping pieces, Hough + road side) and
            applies the optional urban rule. Produces the final lidar lines for the county.
"""
import glob
import json
import logging
import os
import pickle
from collections import Counter

import numpy as np
import pandas as pd
import shapely
from shapely.geometry import LineString, box, shape
from shapely.ops import substring

from . import inputs
from . import plan as planmod
from .evidence import Evidence
from .geo import tf, transform

log = logging.getLogger("plmap")
BK = 10   # process in blocks of 10 x 10 tiles to bound memory


def _strong(sc, th):
    return sc is not None and sc["cover"] >= th["strong_cover"] and sc["contrast"] >= th["strong_contrast"] and (sc["hag"] or 0) >= th["min_hag"]


def _pole_chain(sc, pc):
    """Pole-chain tier: returns at a steady offset in most 30 m bins, at pole height, with little clutter."""
    return sc is not None and sc["cover"] >= pc["cover"] and sc["contrast"] >= pc["contrast"] \
        and pc["min_hag"] <= (sc["hag"] or 0) <= pc["max_hag"]


def mapped_lines(cfg, cty):
    """[(props, utm_geom)] for OSM lines and any extra line files."""
    feats, _ = inputs.osm_county(cfg, cty)
    T = tf(4326, cty["epsg"]).transform
    return [(f["properties"], transform(T, shape(f["geometry"]))) for f in feats] + inputs.extra_lines(cfg, cty)


def finalize(cfg, cty):
    S = cfg.tile_size_m; th = cfg.thresholds; key = cty["key"]
    td = os.path.dirname(cfg.cdir(key, "tiles", "x"))
    tiles = [tuple(map(int, os.path.basename(f)[:-4].split("_"))) for f in glob.glob(td + "/*.npz")]
    if not tiles:
        log.warning("%s: no tile outputs (no lidar?)", key)
        pickle.dump(pd.DataFrame(), open(cfg.cdir(key, "lines_raw.pkl"), "wb"))
        pd.DataFrame().to_parquet(cfg.cdir(key, "roadside.parquet")); pd.DataFrame().to_parquet(cfg.cdir(key, "mapped_scores.parquet"))
        return
    tileset = set(tiles)
    pcfg = th.get("pole_chain") or {}; pc_on = bool(pcfg.get("enabled"))
    B = inputs.buildings(cfg, cty); bpoly = shapely.from_wkb(B.wkb.values) if len(B) else np.array([])
    btree = shapely.STRtree(bpoly) if len(bpoly) else None
    cov = planmod.load_cov(cfg, cty)
    G = mapped_lines(cfg, cty)
    area = inputs.county_area(cfg, cty)
    Pc = [p for p in inputs.road_pieces(inputs.roads(cfg, cty)) if p["geom"].intersects(area)]

    def tk(g):
        c = g.centroid; return (int(c.x // S) // BK, int(c.y // S) // BK)
    blocks = {}
    for j, p in enumerate(Pc):
        blocks.setdefault(tk(p["geom"]), {"roads": [], "ex": []})["roads"].append(j)
    expieces = []
    for pr, gm in G:
        for ls in getattr(gm, "geoms", [gm]):
            if ls.geom_type != "LineString":
                continue
            n = max(int(ls.length // 100), 1)
            for i in range(n):
                pc = substring(ls, i * ls.length / n, (i + 1) * ls.length / n)
                if pc.length >= 30:
                    expieces.append((pr, pc)); blocks.setdefault(tk(pc), {"roads": [], "ex": []})["ex"].append(len(expieces) - 1)
    for tx, ty in tiles:
        blocks.setdefault((tx // BK, ty // BK), {"roads": [], "ex": []})
    road_rows, lines, ex_rows = [], [], []
    for bi, (bk, items) in enumerate(sorted(blocks.items())):
        tb = (bk[0] * BK - 1, bk[1] * BK - 1, bk[0] * BK + BK, bk[1] * BK + BK)
        if not any(tb[0] <= x <= tb[2] and tb[1] <= y <= tb[3] for x, y in tileset):
            continue
        bb = box(tb[0] * S, tb[1] * S, (tb[2] + 1) * S, (tb[3] + 1) * S)
        E = Evidence(td, S, bmask=bpoly[btree.query(bb)] if btree is not None else None, cov=cov, tbox=tb, min_hag=4.5)
        if len(E.xy) == 0:
            continue
        for j in items["roads"]:
            gm = Pc[j]["geom"]
            if not E.covered(gm):
                continue
            for side in (1, -1):
                lo_, hi_ = (1.5, 25) if side > 0 else (-25, -1.5)
                sc = E.score(gm, lo=lo_, hi=hi_)
                road_rows.append(dict(j=j, side=side, mtfcc=Pc[j]["mtfcc"], wkt=gm.wkt, **sc))
                kind = "road_side" if _strong(sc, th) else None
                if kind is None and pc_on and sc is not None:
                    s2 = E.score(gm, lo=lo_, hi=hi_, binm=pcfg["bin_m"], minlin=0.0)
                    if _pole_chain(s2, pcfg):
                        sc, kind = s2, "road_side_poles"
                if kind:
                    try:
                        og = gm.offset_curve(sc["offset"])
                    except Exception as e:     # degenerate road piece: no offset line
                        log.debug("offset_curve failed: %r", e)
                        continue
                    if og.is_empty:
                        continue
                    if og.geom_type != "LineString":
                        og = max(og.geoms, key=lambda x: x.length)
                    if og.length >= 20:
                        lines.append(dict(geom=og, kind=kind, road=Pc[j]["name"], **{k: sc[k] for k in ("cover", "contrast", "hag", "offset")}))
        for i in items["ex"]:
            pr, pc = expieces[i]
            if E.covered(pc):
                sc = E.score(pc, lo=-10, hi=10)
                ex_rows.append(dict(line_id=pr.get("line_id"), source=pr.get("source"), osm_power=pr.get("osm_power"), wkt=pc.wkt, **sc))
        for tx in range(bk[0] * BK, bk[0] * BK + BK):
            for ty in range(bk[1] * BK, bk[1] * BK + BK):
                f = os.path.join(td, f"{tx}_{ty}.json")
                if (tx, ty) not in tileset or not os.path.exists(f):
                    continue
                for ln in json.load(open(f)).get("lines", []):
                    gl = LineString(ln["coords"])
                    if gl.length < 30 or not E.covered(gl):
                        continue
                    sc = E.score(gl, lo=-3, hi=3)
                    if sc and sc["cover"] >= th["offroad_cover"] and sc["contrast"] >= th["strong_contrast"] and (sc["hag"] or 0) >= th["min_hag"]:
                        lines.append(dict(geom=gl, kind="off_road", road=None, **{k: sc[k] for k in ("cover", "contrast", "hag", "offset")}))
        if bi % 20 == 0:
            log.info("%s finalize block %d/%d: %d road sides, %d lines", key, bi, len(blocks), len(road_rows), len(lines))
    L = pd.DataFrame(lines)
    if len(L):
        exb = shapely.union_all([g for p, g in G if str(p.get("source", "")).startswith("OpenStreetMap")]).buffer(th["new_line_buffer_m"]) if G else None
        L["new_geom"] = L.geom.apply(lambda x: x.difference(exb) if exb is not None and not exb.is_empty else x)
    pickle.dump(L, open(cfg.cdir(key, "lines_raw.pkl"), "wb"))
    pd.DataFrame(road_rows).to_parquet(cfg.cdir(key, "roadside.parquet"))
    pd.DataFrame(ex_rows).to_parquet(cfg.cdir(key, "mapped_scores.parquet"))
    log.info("%s finalize: %d raw lidar lines, %d road sides scored", key, len(L), len(road_rows))


def _pole_checks(K, th):
    """Pole-chain road sides: drop those that only shadow a wire line across the road, and keep as
    'high' only those in a run of at least pole_chain.min_run_m of connected lidar lines (wire or pole).
    Short isolated chains (streetlights in a cul-de-sac, a few roadside trees) become 'pole_chain_short'
    (exported as confidence = low_review)."""
    pc = th.get("pole_chain") or {}
    isp = (K.kind == "road_side_poles").values
    if not isp.any():
        return K
    wire = [g for g, k, t in zip(K.final_geom, K.kind, K.tier) if k != "road_side_poles" and t == "high"]
    if wire:
        wu = shapely.union_all([g.buffer(pc.get("shadow_m", 20.0)) for g in wire])
        shadow = np.array([p and g.intersection(wu).length > 0.5 * g.length for g, p in zip(K.final_geom, isp)])
        K = K[~shadow].copy(); isp = (K.kind == "road_side_poles").values
    hi = (K.tier == "high").values
    G = list(K.final_geom)
    blobs = shapely.union_all([g.buffer(pc.get("join_m", 12.0)) for g, h in zip(G, hi) if h])
    parts = list(getattr(blobs, "geoms", [blobs]))
    T = shapely.STRtree(parts)
    run = np.zeros(len(parts))
    for g, h in zip(G, hi):
        if h:
            run[T.query(g.centroid, predicate="intersects")] += g.length
    for i, (g, p, h) in enumerate(zip(G, isp, hi)):
        if p and h:
            ix = T.query(g.centroid, predicate="intersects")
            if not len(ix) or run[ix].max() < pc.get("min_run_m", 300.0):
                K.iat[i, K.columns.get_loc("tier")] = "pole_chain_short"
    return K


def urban_tiles(cfg, cty):
    B = inputs.buildings(cfg, cty); S = cfg.tile_size_m
    c = Counter(zip((B.x // S).astype(int), (B.y // S).astype(int)))
    return {k for k, v in c.items() if v >= cfg.urban_min_buildings}


def dedupe(cfg, cty):
    th = cfg.thresholds; key = cty["key"]; S = cfg.tile_size_m
    L = pickle.load(open(cfg.cdir(key, "lines_raw.pkl"), "rb"))
    if not len(L):
        pickle.dump(L, open(cfg.cdir(key, "lines_final.pkl"), "wb")); return L
    L["tier"] = "high"
    if cfg.urban_rule:
        urb = urban_tiles(cfg, cty)

        def ok(r):
            c = r.geom.centroid
            if (int(c.x // S), int(c.y // S)) not in urb:
                return True
            if r.kind == "road_side_poles":
                return False                       # dense blocks: streetlights and signs mimic pole chains (dropped below)
            if r.kind == "off_road":
                return r.cover >= th["urban_offroad_cover"] and r.contrast >= th["urban_contrast"]
            return r.cover >= th["urban_cover"] and r.contrast >= th["urban_contrast"]
        L.loc[~L.apply(ok, axis=1), "tier"] = "urban_borderline"
        L = L[~((L.kind == "road_side_poles") & (L.tier == "urban_borderline"))]   # in dense blocks, pole chains are mostly streetlights: drop
    L["_k"] = L.kind.map({"road_side": 0, "road_side_poles": 1}).fillna(2)
    L = L.sort_values(["tier", "_k", "cover"], ascending=[True, True, False]).drop(columns="_k").reset_index(drop=True)  # high first; wire road sides, then pole chains, then off-road
    L = L[L.new_geom.apply(lambda g: (not g.is_empty) and g.length >= 20)].reset_index(drop=True)
    G = list(L.new_geom); T = shapely.STRtree(G); kept, final = set(), {}
    buf = th["dedupe_buffer_m"]
    for i, g in enumerate(G):
        nb = [j for j in T.query(g.buffer(buf)) if j < i and j in kept]
        if nb:
            u = shapely.union_all([final[j].buffer(buf) for j in nb])
            if g.intersection(u).length > 0.5 * g.length:
                continue
            g = g.difference(u)
            if g.length < 20:
                continue
        kept.add(i); final[i] = g
    K = L.loc[sorted(kept)].copy(); K["final_geom"] = [final[i] for i in sorted(kept)]
    K = _pole_checks(K, th)
    K["km"] = K.final_geom.apply(lambda x: x.length / 1000)
    pickle.dump(K, open(cfg.cdir(key, "lines_final.pkl"), "wb"))
    log.info("%s dedupe: %.1f km high-tier, %.1f km low-review (urban borderline or short pole chain)", key, K[K.tier == "high"].km.sum(), K[K.tier != "high"].km.sum())
    return K
