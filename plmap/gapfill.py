"""Continuity gap fill: bridge breaks in a confirmed line where the line clearly continues.

Candidates are road-side pieces without strong evidence. A candidate (or a connected chain of them, at most
component_max_m long) is filled only when confirmed lines touch it at both ends and run in the same direction
(within 35 deg) - a T-junction does not count. Classes:
  lidar_weak          weaker wire returns at the same offset (cover/contrast thresholds in config.gapfill)
  single_missing_span one candidate <= single_span_max_m with no evidence, not on 4WD tracks/driveways
  pole                only OSM/Mapillary poles along it -> review layer (about 60% plausible in PA)
  end_snap            aligned line ends less than end_snap_max_m apart are joined
Fills on both sides of a road, or alongside an existing line, are dropped.
"""
import logging
import pickle

import numpy as np
import pandas as pd
import shapely
import shapely.ops
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point

from . import inputs
from .lines import mapped_lines

log = logging.getLogger("plmap")


def _support(cfg, cty):
    K = pickle.load(open(cfg.cdir(cty["key"], "lines_final.pkl"), "rb"))
    sup = list(K[K.tier == "high"].final_geom) if len(K) else []
    M = pd.read_parquet(cfg.cdir(cty["key"], "mapped_scores.parquet"))
    conf = set()
    if len(M):   # extra (non-OSM) lines count as support only where lidar confirms at least part of them
        M["strong"] = (M.cover >= cfg.thresholds["strong_cover"]) & (M.contrast >= cfg.thresholds["strong_contrast"])
        conf = set(M.groupby("line_id").strong.mean().loc[lambda s: s >= 0.2].index)
    for p, g in mapped_lines(cfg, cty):
        if str(p.get("source", "")).startswith("OpenStreetMap"):
            if p.get("osm_power") != "line":
                sup.append(g)
        elif p.get("line_id") in conf:
            sup.append(g)
    return [g for g in sup if not g.is_empty]


def run(cfg, cty):
    gc = cfg.gapfill; th = cfg.thresholds; key = cty["key"]
    support = _support(cfg, cty)
    if not support:
        pickle.dump(pd.DataFrame(), open(cfg.cdir(key, "gapfills.pkl"), "wb")); return
    ST = shapely.STRtree(support)
    R = pd.read_parquet(cfg.cdir(key, "roadside.parquet"))
    if not len(R):
        pickle.dump(pd.DataFrame(), open(cfg.cdir(key, "gapfills.pkl"), "wb")); return
    R["strong"] = (R.cover >= th["strong_cover"]) & (R.contrast >= th["strong_contrast"]) & (R.hag.fillna(0) >= th["min_hag"])
    R = R.drop_duplicates(["wkt", "side"]).reset_index(drop=True); R["geom"] = R.wkt.apply(shapely.from_wkt)
    _, op = inputs.osm_county(cfg, cty); op = op[op.cls == "power_pole"]
    otree = cKDTree(op[["x", "y"]].values) if len(op) else None
    mp = inputs.mapillary_poles(cfg, cty); mtree = cKDTree(mp[["x", "y"]].values) if len(mp) else None
    cands = []
    for _, r in R[~R.strong].iterrows():
        g = r.geom
        if g.length < 30:
            continue
        near = ST.query(g.buffer(30))
        if len(near) == 0:
            continue
        a = np.array(g.coords[0]); b = np.array(g.coords[-1])
        with np.errstate(invalid="ignore"):   # a closed loop has no direction: u is NaN and no offset matches (as intended)
            u = (b - a) / np.linalg.norm(b - a)
        nrm = np.array([-u[1], u[0]])
        offs = []
        for k in near:
            q = shapely.ops.nearest_points(ST.geometries[k], g)
            o = (np.array(q[0].coords[0]) - np.array(q[1].coords[0])) @ nrm
            if 1.5 <= r.side * o <= 25:
                offs.append(o)
        own = (r.n >= 3) and (r.hag or 0) >= th["min_hag"] and r.offset is not None and not np.isnan(r.offset)
        if not offs and not own:
            continue
        o = r.offset if own and (not offs or min(abs(r.offset - x) for x in offs) <= 4) else (min(offs, key=abs) if offs else r.offset)
        try:
            fg = g.offset_curve(o)
        except Exception as e:     # offset fails on some degenerate geometries: skip that candidate
            log.debug("offset_curve failed: %r", e)
            continue
        if fg.is_empty:
            continue
        if fg.geom_type != "LineString":
            fg = max(fg.geoms, key=lambda x: x.length)
        if fg.length < 25:
            continue
        if sum(ST.geometries[k].intersection(fg.buffer(8)).length for k in ST.query(fg.buffer(8))) > 0.5 * fg.length:
            continue   # already covered
        if sum(ST.geometries[k].intersection(fg.buffer(20)).length for k in ST.query(fg.buffer(20))) > 0.5 * fg.length:
            continue   # a line already runs alongside (other side of the road)
        weak = own and abs(r.offset - o) <= 3 and r.cover >= gc["weak_cover"] and r.contrast >= gc["weak_contrast"] and r.n >= gc["weak_min_n"]
        pts = np.array([fg.interpolate(s).coords[0] for s in np.arange(0, fg.length + 1, 5)])
        npo = len(set(j for jj in otree.query_ball_point(pts, 8) for j in jj)) if otree is not None else 0
        nmly = len(set(j for jj in mtree.query_ball_point(pts, 12) for j in jj)) if mtree is not None else 0
        need = max(1, int(fg.length // 70))
        ev = "lidar_weak" if weak else ("pole" if npo + nmly >= need else None)
        cands.append(dict(geom=fg, len=fg.length, ev=ev, cover=r.cover, contrast=r.contrast, osm_poles=npo, mly_poles=nmly, road=r.mtfcc))
    C = pd.DataFrame(cands)
    log.info("%s gap candidates: %d", key, len(C))
    A = pd.DataFrame()
    if len(C):
        G = list(C.geom); CT = shapely.STRtree(G); parent = list(range(len(G)))

        def f(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]; x = parent[x]
            return x
        ends = {}
        for i, g in enumerate(G):
            ends[i] = []
            cs = np.array(g.coords); dfill = cs[-1] - cs[0]; dfill = dfill / np.linalg.norm(dfill)
            for ep in (Point(g.coords[0]), Point(g.coords[-1])):
                for j in CT.query(ep.buffer(12)):
                    if j != i and G[j].distance(ep) <= 12:
                        parent[f(i)] = f(j)
                sup = []
                for k in ST.query(ep.buffer(12)):
                    sg = ST.geometries[k]
                    if sg.distance(ep) > 12:
                        continue
                    t = sg.project(ep)
                    ds = np.array(sg.interpolate(min(t + 10, sg.length)).coords[0]) - np.array(sg.interpolate(max(t - 10, 0)).coords[0])
                    n = np.linalg.norm(ds)
                    if n and abs((ds / n) @ dfill) >= np.cos(np.radians(35)):
                        sup.append(k)
                ends[i].append(sup)
        C["comp"] = [f(i) for i in range(len(G))]
        acc = []
        for _, s in C.groupby("comp"):
            idx = list(s.index)
            contacts = [(i, e) for i in idx for e in (0, 1) if ends[i][e]]
            sup_ids = set(k for i, e in contacts for k in ends[i][e])
            closed = len(contacts) >= 2 and (len(sup_ids) >= 2 or len(set(i for i, _ in contacts)) >= 2 or (len(idx) == 1 and all(ends[idx[0]])))
            if not closed or s.len.sum() > gc["component_max_m"]:
                continue
            noev = s[s.ev.isna()]
            if len(noev) == 1 and not (noev.len.iloc[0] <= gc["single_span_max_m"] and noev.road.iloc[0] not in ("S1740", "S1500") and all(ends[noev.index[0]])):
                continue
            if len(noev) > 1:
                continue
            for i in idx:
                acc.append(dict(C.loc[i]) | {"gap_class": "single_missing_span" if pd.isna(C.loc[i, "ev"]) else C.loc[i, "ev"], "gap_len_m": round(s.len.sum())})
        A = pd.DataFrame(acc)
    if len(A):   # drop duplicate fills (two sides of a road), evidence-backed first
        A["p"] = A.gap_class.map({"lidar_weak": 0, "pole": 1, "single_missing_span": 2}); A = A.sort_values(["p", "cover"], ascending=[True, False]).reset_index(drop=True)
        GG = list(A.geom); TT = shapely.STRtree(GG); keep = []
        for i, g in enumerate(GG):
            nb = [j for j in TT.query(g.buffer(22)) if j in keep]
            if nb and g.intersection(shapely.union_all([GG[j].buffer(22) for j in nb])).length > 0.5 * g.length:
                continue
            keep.append(i)
        A = A.loc[keep].reset_index(drop=True)
    # end snapping across all lines and fills
    allg = support + (list(A.geom) if len(A) else [])
    E = []
    for k, g in enumerate(allg):
        for ls in getattr(g, "geoms", [g]):
            if ls.geom_type != "LineString" or ls.length < 20:
                continue
            cs = np.array(ls.coords)
            for p0, p1 in ((cs[0], cs[min(3, len(cs) - 1)]), (cs[-1], cs[max(-4, -len(cs))])):
                d = p0 - p1; n = np.linalg.norm(d)
                if n > 0:
                    E.append((k, p0, d / n))
    snaps = []
    if E:
        pts = np.array([e[1] for e in E]); used = set()
        for i, j in sorted(cKDTree(pts).query_pairs(gc["end_snap_max_m"]), key=lambda ij: np.linalg.norm(pts[ij[0]] - pts[ij[1]])):
            ki, pi, di = E[i]; kj, pj, dj = E[j]
            if ki == kj or i in used or j in used:
                continue
            v = pj - pi; L = np.linalg.norm(v)
            if L < 3:
                continue
            v = v / L
            if di @ v > np.cos(np.radians(30)) and dj @ (-v) > np.cos(np.radians(30)):
                seg = LineString([pi, pj])
                if not any(allg[k].intersection(seg.buffer(3)).length > 0.6 * L for k in ST.query(seg.buffer(3))):
                    snaps.append(dict(geom=seg, len=L, ev="end_snap", gap_class="end_snap", gap_len_m=round(L), cover=np.nan, contrast=np.nan, osm_poles=0, mly_poles=0))
                    used.update([i, j])
    if snaps:
        A = pd.concat([A, pd.DataFrame(snaps)], ignore_index=True)
    pickle.dump(A, open(cfg.cdir(key, "gapfills.pkl"), "wb"))
    if len(A):
        log.info("%s gap fills: %s", key, A.groupby("gap_class").len.sum().div(1000).round(1).to_dict())
