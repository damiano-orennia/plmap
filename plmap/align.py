"""Final alignment step: make a line that is obviously one line come out as one continuous feature.

Runs per county inside `package`, in UTM, on items = dict(role 'osm'|'lidar'|'fill', standard: bool, geom, props).
Order (align()):  osm_shadow -> split off non-distribution context -> _align (road-axis chains, off-road corridors,
end snaps) -> short_beside_osm -> _filter_poles -> road_bridge -> corridor_bridge -> merge_simple_chains ->
resolve_side_overlaps -> merge_simple_chains.  Every step, its thresholds and the reason for it: docs/APPROACH.md §8.

Conventions
- Road axes: TIGER roads merged by name (`_axes`). A piece "fits" an axis when it runs along it (`_fit`), giving a
  station range s0..s1 along the axis and a signed offset (positive = left of the axis direction).
- OSM (mapped) lines are anchors: their geometry is never changed and they never merge with lidar.
- Poles are evidence inside gaps only; they never create a line on their own.
- New items made here are gap fills (role 'fill') with gap_fill_class road_bridge / corridor_bridge / side_switch;
  merged lines get gap_fill_class 'combined' when they mix lidar and fills.
"""
import logging

import numpy as np
import shapely
from shapely.geometry import LineString, MultiLineString, Point
from shapely.ops import linemerge, nearest_points, substring, unary_union

log = logging.getLogger("plmap")
W = {"road_side": 3.0, "off_road": 3.0, "road_side_poles": 2.0, None: 1.0}


_AXES_CACHE = {}    # id(road_list) -> (road_list, axes); cleared at the start of every align() call


def _axes(road_list):
    """Road centrelines merged by name into long axes (pieces under 30 m dropped). Memoized per align() run so all
    steps share one axes list (and the _fit cache, which is keyed on it)."""
    hit = _AXES_CACHE.get(id(road_list))
    if hit is not None and hit[0] is road_list:
        return hit[1]
    out = _axes_build(road_list)
    _AXES_CACHE[id(road_list)] = (road_list, out)
    return out


def _axes_build(road_list):
    by = {}
    for r in road_list:
        by.setdefault(r["name"] or f"_{id(r)}", []).append(r["geom"])
    out = []
    for gs in by.values():
        m = linemerge(unary_union(gs)) if len(gs) > 1 else gs[0]
        out += [g for g in getattr(m, "geoms", [m]) if g.length >= 30]
    return out


_FIT_CACHE = {}     # (id(axes), wkb) -> fit; cleared at the start of every align() call


def _fit(part, axes, tree, max_d=30.0, min_share=0.8, max_ang=25.0):
    """(axis index, s0, s1, signed offset) if `part` runs along a road axis, else None.

    `part` is sampled at 5-20 points; for each nearby axis the points are projected onto it. The axis fits when
    at least `min_share` of the points lie within `max_d` m and the headings agree within `max_ang` degrees; the
    closest such axis (median distance) wins. The offset is signed: positive = left of the axis direction, as in
    shapely.offset_curve. Vectorized with shapely 2 array functions and memoized per align() run, because the
    same pieces are fitted by several steps (alignment, road bridge, side check)."""
    if part.length < 5:
        return None
    key = (id(axes), part.wkb)
    if key in _FIT_CACHE:
        return _FIT_CACHE[key]
    n = max(5, min(20, int(part.length // 10)))
    pts = shapely.line_interpolate_point(part, np.linspace(0, 1, n), normalized=True)
    P = shapely.get_coordinates(pts)
    v_part = np.subtract(part.coords[-1], part.coords[0]); n_part = np.linalg.norm(v_part)
    best = None
    for a in tree.query(part, predicate="dwithin", distance=max_d):
        ax = axes[a]
        s = shapely.line_locate_point(ax, pts)
        Q = shapely.get_coordinates(shapely.line_interpolate_point(ax, s))
        d = np.hypot(*(P - Q).T)
        if (d <= max_d).mean() < min_share:
            continue
        # heading check
        v_ax = Q[-1] - Q[0]; n_ax = np.linalg.norm(v_ax)
        if n_ax < 1e-6 or n_part < 1e-6:
            continue
        if abs(np.dot(v_part, v_ax)) / (n_part * n_ax) < np.cos(np.radians(max_ang)):
            continue
        # signed offset: side of the axis tangent (2 m chord around each projected point) the sample lies on
        A0 = shapely.get_coordinates(shapely.line_interpolate_point(ax, np.maximum(s - 1, 0)))
        A1 = shapely.get_coordinates(shapely.line_interpolate_point(ax, np.minimum(s + 1, ax.length)))
        t = A1 - A0; w = P - Q
        sg = np.sign(t[:, 0] * w[:, 1] - t[:, 1] * w[:, 0]); sg[sg == 0] = 1.0
        off = float(np.median(sg * d)); med = float(np.median(d))
        if best is None or med < best[4]:
            best = (int(a), float(s.min()), float(s.max()), off, med)
    res = None if best is None else best[:4]
    _FIT_CACHE[key] = res
    return res


def _draw(ax, s0, s1, off):
    s0, s1 = max(0.0, s0), min(ax.length, s1)
    if s1 - s0 < 1:
        return None
    base = substring(ax, s0, s1)
    if abs(off) < 0.5:
        return base
    g = base.offset_curve(off, join_style="mitre", mitre_limit=2.0)
    if g.is_empty:
        return None
    if g.geom_type == "MultiLineString":
        g = max(g.geoms, key=lambda x: x.length)
    return g


def _merge_iv(iv, gap):
    iv = sorted(iv); out = []
    for a, b in iv:
        if out and a - out[-1][1] <= gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _subtract(iv, cover, pad=2.0):
    """Station intervals `iv` minus `cover` (both lists of [a, b])."""
    out = []
    for a, b in iv:
        segs = [[a, b]]
        for c0, c1 in cover:
            c0 -= pad; c1 += pad; nxt = []
            for x0, x1 in segs:
                if c1 <= x0 or c0 >= x1:
                    nxt.append([x0, x1]); continue
                if c0 > x0:
                    nxt.append([x0, c0])
                if c1 < x1:
                    nxt.append([c1, x1])
            segs = nxt
        out += [s for s in segs if s[1] - s[0] >= 5]
    return out


def align(items, road_list, join_m=100.0, max_offset_diff_m=15.0, osm_tx_diff_m=6.0, snap_m=8.0, t_snap_m=12.0,
          shadow_tx_m=20.0, shadow_dist_m=15.0, min_keep_m=40.0, bridge=True, merge=True, side_switch=True, poles=None):
    """items: list of dict(role in {'osm','lidar','fill'}, standard: bool, geom: UTM line, props: dict).
    Returns (new_items, stats). OSM items come back unchanged; lidar / fill items that were merged are
    replaced by merged items with props['merged_parts'] = number of pieces.
    First, lidar / fill stretches that run alongside a mapped line (an OSM item with anchor != False) are
    removed: the mapped line already covers them, and partial lidar copies only make the map look broken."""
    _AXES_CACHE.clear(); _FIT_CACHE.clear()
    items, sh = osm_shadow(items, shadow_tx_m, shadow_dist_m, min_keep_m, roads=[r["geom"] for r in road_list])
    # Lines that are not distribution (transmission, unknown high conductors) are context only: they remove lidar that
    # lies right on them (above), but take no part in chaining, bridging, combining or side checks, so they cannot
    # block a join, count as a nearby line, or pull a distribution line onto themselves. They come back unchanged.
    ctx = [it for it in items if not _is_distribution(it)]
    items = [it for it in items if _is_distribution(it)]
    res, st = _align(items, road_list, join_m, max_offset_diff_m, osm_tx_diff_m, snap_m, t_snap_m)
    res, st["short_beside_osm_removed"] = short_beside_osm(res, shadow_tx_m, shadow_dist_m)
    if bridge:
        poles = _filter_poles(poles, road_list)
        PT = _pole_tree(poles)
        res, bst = road_bridge(res, road_list, poles=PT, **(bridge if isinstance(bridge, dict) else {}))
        st.update(bst)
        res, st["corridor_bridges"], st["corridor_bridge_km"] = corridor_bridge(res, road_list, poles=PT)
        st["poles_used_as_evidence"] = 0 if PT is None else len(PT[1])
    if merge:
        pre = res
        res, st["simple_chains_merged"], st["pieces_in_merged_chains"] = merge_simple_chains(res)
        if side_switch:
            res, sst = resolve_side_overlaps(res, road_list, pre)
            st.update(sst)
            if sst.get("side_switches") or sst.get("side_dups_dropped"):
                res, n2, p2 = merge_simple_chains(res)
                st["simple_chains_merged"] += n2
    st.update(sh)
    st["context_only_lines"] = len(ctx)
    _AXES_CACHE.clear(); _FIT_CACHE.clear()          # free memory between counties
    return res + ctx, st


def _filter_poles(poles, road_list, skip_mtfcc=("S1100", "S1630"), hwy_buf=40.0, median_m=3.0, pad=200.0):
    """Drop poles that are not distribution evidence: within `hwy_buf` m of an interstate or ramp (lighting and
    signs), or within `median_m` m of a road centreline (median lighting). Poles outside the roads' extent are dropped."""
    if poles is None or len(poles) == 0 or not road_list:
        return poles
    P = np.asarray(poles)[:, :2]
    x0, y0, x1, y1 = shapely.total_bounds([r["geom"] for r in road_list])
    P = P[(P[:, 0] > x0 - pad) & (P[:, 0] < x1 + pad) & (P[:, 1] > y0 - pad) & (P[:, 1] < y1 + pad)]
    if not len(P):
        return P
    pts = shapely.points(P[:, 0], P[:, 1])
    bad = np.zeros(len(P), bool)
    hw = [r["geom"] for r in road_list if r.get("mtfcc") in skip_mtfcc]
    if hw:
        i, _ = shapely.STRtree(hw).query(pts, predicate="dwithin", distance=hwy_buf)
        bad[np.unique(i)] = True
    i, _ = shapely.STRtree([r["geom"] for r in road_list]).query(pts, predicate="dwithin", distance=median_m)
    bad[np.unique(i)] = True
    return P[~bad]


def _pole_tree(poles):
    """(STRtree, points) of pole positions (OSM + Mapillary, UTM), or None."""
    if poles is None or len(poles) == 0:
        return None
    P = np.asarray(poles)[:, :2].astype(float)
    pts = shapely.points(P[:, 0], P[:, 1])
    return shapely.STRtree(pts), pts


def _poles_along(PT, seg, buf=15.0):
    """number of distinct poles within `buf` m of `seg` (poles closer than 15 m to each other count once)"""
    if PT is None or seg is None or seg.length <= 0:
        return 0
    tree, pts = PT
    k = tree.query(seg, predicate="dwithin", distance=buf)
    s = np.sort(shapely.line_locate_point(seg, pts[k])) if len(k) else []
    n, last = 0, -1e9
    for v in s:
        if v - last >= 15.0:
            n += 1; last = v
    return n


def _is_distribution(it):
    if it["props"].get("osm_power") in ("line", "minor_line_tx"):
        return False
    pt = str(it["props"].get("power_type") or "distribution")
    return pt.startswith("distribution")


def osm_shadow(items, tx_m=30.0, dist_m=15.0, min_keep_m=40.0, step=10.0, max_ang=25.0, roads=None):
    """Cut out of every standard lidar / gap-fill line the stretches that run parallel to a mapped line
    (within tx_m of a transmission line, osm_power = 'line', or dist_m of any other mapped line, heading
    within max_ang degrees). Remaining stretches shorter than min_keep_m are dropped too.
    A stretch on the other side of a road from the mapped line is never removed: a line on each side of
    a wide road is two lines, not a duplicate."""
    RG = [r for r in (roads or []) if r is not None and not r.is_empty]
    RT = shapely.STRtree(RG) if RG else None

    def across_road(a, b):
        if RT is None:
            return False
        seg = LineString([a, b])
        return any(RG[r].crosses(seg) or RG[r].intersects(seg) for r in RT.query(seg))
    parts = _osm_parts(items)
    if not parts:
        return items, dict(osm_dup_km_removed=0.0, osm_dup_features_removed=0)
    PG = [p for p, _ in parts]; TX = [tx for _, tx in parts]; T = shapely.STRtree(PG)
    out = []; km = 0.0; nrm = 0
    for it in items:
        g = it["geom"]
        if it["role"] == "osm" or not it["standard"] or g.geom_type not in ("LineString", "MultiLineString"):
            out.append(it); continue
        cand = T.query(g.buffer(tx_m))
        if not len(cand):
            out.append(it); continue
        keep = []
        for p in getattr(g, "geoms", [g]):
            if p.length < 1:
                continue
            ts, cov = _beside(p, PG, TX, cand, tx_m, dist_m, step, max_ang, across_road); n = len(ts)
            # runs of uncovered samples become the kept stretches
            k = 0
            while k < n:
                if cov[k]:
                    k += 1; continue
                j = k
                while j + 1 < n and not cov[j + 1]:
                    j += 1
                t0 = 0.0 if k == 0 else (ts[k - 1] + ts[k]) / 2; t1 = p.length if j == n - 1 else (ts[j] + ts[j + 1]) / 2
                if t1 - t0 >= min_keep_m or (k == 0 and j == n - 1):
                    keep.append(substring(p, t0, t1))
                k = j + 1
        L0 = g.length; L1 = sum(q.length for q in keep)
        if L1 < 0.5 * L0:          # mostly a copy of the mapped line: drop the leftovers too
            keep, L1 = [], 0.0
        km += (L0 - L1) / 1000
        if not keep:
            nrm += 1; continue
        if L1 < L0 - 0.5:
            it = dict(it); it["geom"] = keep[0] if len(keep) == 1 else MultiLineString([list(q.coords) for q in keep])
            if len(keep) > 1:          # split into separate items so each can be aligned on its own
                for q in keep:
                    out.append(dict(it, geom=q, props=dict(it["props"])))
                continue
        out.append(it)
    return out, dict(osm_dup_km_removed=round(km, 1), osm_dup_features_removed=nrm)


def _beside(p, PG, TX, cand, tx_m, dist_m, step=10.0, max_ang=25.0, across_road=None):
    """Sample `p` every `step` m; True where a mapped line (PG[j], TX[j] = transmission) runs alongside it."""
    n = max(2, int(p.length // step) + 1); ts = np.linspace(0, p.length, n)
    cov = np.zeros(n, bool)
    for k, t in enumerate(ts):
        q = p.interpolate(t); a0 = p.interpolate(max(t - 3, 0)); a1 = p.interpolate(min(t + 3, p.length))
        v = np.subtract(a1.coords[0], a0.coords[0])
        for j in cand:
            d = PG[j].distance(q)
            if d > (tx_m if TX[j] else dist_m):
                continue
            if across_road is not None and d > 4 and across_road(q.coords[0], PG[j].interpolate(PG[j].project(q)).coords[0]):
                continue
            s = PG[j].project(q); b0 = PG[j].interpolate(max(s - 3, 0)); b1 = PG[j].interpolate(min(s + 3, PG[j].length))
            w = np.subtract(b1.coords[0], b0.coords[0])
            nv, nw = np.linalg.norm(v), np.linalg.norm(w)
            if nv > 0 and nw > 0 and abs(np.dot(v, w)) / (nv * nw) >= np.cos(np.radians(max_ang)):
                cov[k] = True; break
    return ts, cov


def _osm_parts(items):
    A = [(it["geom"], it["props"].get("osm_power") == "line") for it in items
         if it["role"] == "osm" and it.get("anchor", True) and it["standard"]]
    return [(p, tx) for g, tx in A for p in getattr(g, "geoms", [g]) if p.geom_type == "LineString" and p.length > 1]


def short_beside_osm(items, tx_m=40.0, dist_m=15.0, max_len=300.0, share=0.7):
    """After alignment: drop short lidar / fill lines (under max_len) that run alongside a mapped line for
    at least `share` of their length, even across a road. Next to a long mapped line they add nothing
    and look like broken copies. Longer lines across the road are kept as separate lines."""
    parts = _osm_parts(items)
    if not parts:
        return items, 0
    PG = [p for p, _ in parts]; TX = [tx for _, tx in parts]; T = shapely.STRtree(PG)
    out, n = [], 0
    for it in items:
        g = it["geom"]
        if it["role"] == "osm" or not it["standard"] or g.geom_type not in ("LineString", "MultiLineString") or g.length >= max_len:
            out.append(it); continue
        cand = T.query(g.buffer(tx_m))
        if len(cand):
            c = np.concatenate([_beside(p, PG, TX, cand, tx_m, dist_m)[1] for p in getattr(g, "geoms", [g]) if p.length >= 1] or [np.zeros(1, bool)])
            if c.mean() >= share and max(PG[j].length for j in cand) > g.length:
                n += 1; continue
        out.append(it)
    return out, n


def _align(items, road_list, join_m, max_offset_diff_m, osm_tx_diff_m, snap_m, t_snap_m):
    axes = _axes(road_list)
    if not axes:
        return items, {}
    tree = shapely.STRtree(axes)
    pieces = []   # (axis, s0, s1, off, role, item index, length, weight)
    for i, it in enumerate(items):
        if not it["standard"]:
            continue
        parts = [p for p in getattr(it["geom"], "geoms", [it["geom"]]) if p.geom_type == "LineString"]
        if it["role"] == "osm":
            cut = []
            for p in parts:
                n = max(1, int(round(p.length / 50)))
                cut += [substring(p, k * p.length / n, (k + 1) * p.length / n) for k in range(n)]
            parts = cut
        for p in parts:
            f = _fit(p, axes, tree)
            if f is None:
                continue
            k = it["props"].get("lidar_kind")
            pieces.append((f[0], f[1], f[2], f[3], it["role"], i, p.length, W.get(k, 1.0) * p.length, it["props"].get("osm_power")))
    # a lidar / fill item joins the alignment only if all of it fits one axis (else it is left as is)
    fitted_len = {}
    for pc in pieces:
        if pc[4] != "osm":
            fitted_len[pc[5]] = fitted_len.get(pc[5], 0) + pc[6]
    ok = {i for i, L in fitted_len.items() if items[i]["geom"].geom_type in ("LineString", "MultiLineString") and L >= 0.9 * items[i]["geom"].length}
    pieces = [pc for pc in pieces if pc[4] == "osm" or pc[5] in ok]

    by_axis = {}
    for pc in pieces:
        by_axis.setdefault(pc[0], []).append(pc)
    consumed, new_items = set(), []
    st = dict(chains=0, pieces_merged=0, km_before=0.0, km_after=0.0, km_dup_removed=0.0, osm_joins=0)
    for a, P in by_axis.items():
        ax = axes[a]
        P.sort(key=lambda x: x[1])
        chains = []
        for pc in P:
            placed = False
            for ch in chains[::-1]:
                lim = osm_tx_diff_m if (pc[8] == "line" or ch["tx"]) else max_offset_diff_m
                same_side = np.sign(pc[3]) == np.sign(ch["off"]) or min(abs(pc[3]), abs(ch["off"])) < 3.0
                if pc[1] - ch["s1"] <= join_m and abs(pc[3] - ch["off"]) <= lim and same_side:
                    ch["m"].append(pc); ch["s1"] = max(ch["s1"], pc[2])
                    ws = np.array([m[7] for m in ch["m"]]); os_ = np.array([m[3] for m in ch["m"]])
                    ch["off"] = float(os_[np.argsort(os_)][np.searchsorted(np.cumsum(ws[np.argsort(os_)]), ws.sum() / 2)])
                    ch["tx"] = ch["tx"] or pc[8] == "line"
                    placed = True; break
            if not placed:
                chains.append(dict(m=[pc], s1=pc[2], off=pc[3], tx=pc[8] == "line"))
        for ch in chains:
            mem = [m for m in ch["m"] if m[4] != "osm"]
            idx = sorted({m[5] for m in mem})
            if not idx:
                continue
            osm = [m for m in ch["m"] if m[4] == "osm"]
            if len(idx) == 1 and not osm:
                continue           # a single piece on its own: nothing to align
            iv = _merge_iv([[m[1], m[2]] for m in mem], join_m)
            if osm:
                w = np.array([m[6] for m in osm]); o = np.array([m[3] for m in osm])
                off = float(o[np.argsort(o)][np.searchsorted(np.cumsum(w[np.argsort(o)]), w.sum() / 2)])
                cover = _merge_iv([[m[1], m[2]] for m in osm], 1.0)
                before = sum(b - a for a, b in iv)
                iv = _subtract(iv, cover)
                # extend remaining pieces to touch the OSM line when they end within join_m of it
                ext = []
                for x0, x1 in iv:
                    for c0, c1 in cover:
                        if 0 <= c0 - x1 <= join_m:
                            x1 = c0
                        if 0 <= x0 - c1 <= join_m:
                            x0 = c1
                    ext.append([x0, x1])
                iv = _merge_iv(ext, 0.5)
                st["km_dup_removed"] += max(0.0, before - sum(b - a for a, b in iv)) / 1000
            else:
                off = ch["off"]
            osm_geoms = [items[i]["geom"] for i in sorted({m[5] for m in osm})]
            props = _merge_props([items[i]["props"] for i in idx], [items[i]["role"] for i in idx], [items[i]["geom"].length for i in idx])
            for x0, x1 in iv:
                g = _draw(ax, x0, x1, off)
                if g is None:
                    continue
                if osm_geoms:     # make the joins exact
                    cs = list(g.coords); U = unary_union([x.boundary if x.geom_type == "Polygon" else x for x in osm_geoms])
                    for e in (0, -1):
                        p = Point(cs[e])
                        if p.distance(U) <= join_m:
                            q = nearest_points(U, p)[0]
                            if q.distance(p) <= 3 * max_offset_diff_m:
                                cs[e] = q.coords[0]; st["osm_joins"] += 1
                    g = LineString(cs)
                pr = dict(props); pr["merged_parts"] = len(idx)
                new_items.append(dict(role="lidar" if pr.get("gap_fill") == 0 else "fill", standard=True, geom=g, props=pr))
                st["km_after"] += g.length / 1000
            st["km_before"] += sum(items[i]["geom"].length for i in idx) / 1000
            st["chains"] += 1; st["pieces_merged"] += len(idx)
            consumed.update(idx)
    out = [it for i, it in enumerate(items) if i not in consumed] + new_items
    out, st["offroad_corridors"] = _offroad_corridors(out)
    out, st["offroad_joins"] = _chain_offroad(out)
    st["endpoint_snaps"] = _snap_ends(out, snap_m)
    st["t_snaps"] = _snap_to_lines(out, t_snap_m)
    return out, st


def _merge_props(P, roles, L):
    L = np.array(L, float); lid = [k for k, r in enumerate(roles) if r == "lidar"]
    if lid:
        lk = {}
        for k in lid:
            lk[P[k].get("lidar_kind")] = lk.get(P[k].get("lidar_kind"), 0) + L[k]
        main = max(lid, key=lambda k: L[k]); pr = dict(P[main]); pr["lidar_kind"] = max(lk, key=lk.get)
        hs = [P[k].get("wire_height_m") for k in lid if P[k].get("wire_height_m") is not None]
        pr["wire_height_m"] = round(float(np.median(hs)), 1) if hs else None
        for f, nd in (("lidar_wire_cover", 2), ("lidar_pole_cover", 2), ("lidar_contrast", 1)):
            v = [(P[k].get(f), L[k]) for k in lid if P[k].get(f) is not None]
            pr[f] = round(float(sum(a * b for a, b in v) / sum(b for _, b in v)), nd) if v else None
        pr["gap_fill"] = 0; pr["gap_fill_class"] = None; pr["gap_evidence"] = None
    else:
        main = int(np.argmax(L)); pr = dict(P[main])
    return pr


def _snap_ends(items, snap_m):
    """Move a standard line's free end onto another standard line's end when they are within snap_m."""
    idx = [i for i, it in enumerate(items) if it["standard"] and it["role"] != "osm" and it["geom"].geom_type == "LineString"]
    ends = []
    for i in idx:
        cs = items[i]["geom"].coords
        ends += [(i, 0, cs[0]), (i, -1, cs[-1])]
    if not ends:
        return 0
    P = shapely.points([e[2] for e in ends]); T = shapely.STRtree(P); n = 0; done = set()
    for k, (i, e, xy) in enumerate(ends):
        if k in done:
            continue
        nb = [j for j in T.query(P[k].buffer(snap_m)) if j != k and ends[j][0] != i and j not in done]
        if not nb:
            continue
        j = min(nb, key=lambda j: P[j].distance(P[k]))
        if P[j].distance(P[k]) > snap_m:
            continue
        if P[j].distance(P[k]) < 0.01:
            done.update((k, j)); continue
        m = ((xy[0] + ends[j][2][0]) / 2, (xy[1] + ends[j][2][1]) / 2)
        for (ii, ee) in ((i, e), (ends[j][0], ends[j][1])):
            cs = list(items[ii]["geom"].coords); cs[ee] = m; items[ii]["geom"] = LineString(cs)
        done.update((k, j)); n += 1
    return n


def _snap_to_lines(items, d_max, min_len=30.0):
    """A free end of a standard lidar / gap-fill line that stops short of (or overshoots) another standard
    line by at most d_max metres is moved onto that line, so T-junctions and joins onto OSM lines touch."""
    idx = [i for i, it in enumerate(items) if it["standard"]]
    G = [items[i]["geom"] for i in idx]
    if not G:
        return 0
    T = shapely.STRtree(G); n = 0
    for k, i in enumerate(idx):
        it = items[i]
        if it["role"] == "osm" or it["geom"].geom_type != "LineString" or it["geom"].length < min_len:
            continue
        cs = list(it["geom"].coords); moved = False
        for e in (0, -1):
            p = Point(cs[e])
            nb = [j for j in T.query(p.buffer(d_max)) if j != k]
            if not nb or any(G[j].distance(p) < 0.05 for j in nb):
                continue
            j = min(nb, key=lambda j: G[j].distance(p))
            if G[j].distance(p) > d_max:
                continue
            q = nearest_points(G[j], p)[0]
            # only if the move roughly continues the line (not a sideways jump)
            a = np.subtract(cs[e], cs[1 if e == 0 else -2]); b = np.subtract(q.coords[0], cs[e])
            nb_ = np.linalg.norm(b)
            if nb_ > 3.0 and np.dot(a, b) / (np.linalg.norm(a) * nb_ + 1e-9) < 0.5:
                continue        # target is sideways or behind: a parallel line, not a join
            cs[e] = q.coords[0]; moved = True; n += 1
        if moved:
            it["geom"] = LineString(cs); G[k] = it["geom"]
    return n


def _chain_offroad(items, gap_m=120.0, max_ang=15.0, max_lat=10.0):
    """Join off-road lidar lines that continue each other: an end within gap_m of another line's end, both
    pointing the same way (within max_ang degrees) and at most max_lat metres sideways of each other's line.
    The two become one LineString (the gap is bridged straight). Repeats until nothing more joins."""
    def ok(it):
        return (it["standard"] and it["role"] == "lidar" and it["props"].get("lidar_kind") == "off_road"
                and it["geom"].geom_type == "LineString" and it["geom"].length >= 10)
    joins = 0
    while True:
        idx = [i for i, it in enumerate(items) if ok(it)]
        E = []
        for i in idx:
            cs = np.array(items[i]["geom"].coords)
            for e in (0, -1):
                inner = items[i]["geom"].interpolate(min(15.0, items[i]["geom"].length / 2) if e == 0 else max(items[i]["geom"].length - 15.0, items[i]["geom"].length / 2))
                d = cs[e] - np.array(inner.coords[0]); d = d / (np.linalg.norm(d) + 1e-9)   # outward direction
                E.append((i, e, cs[e], d))
        if len(E) < 2:
            break
        P = shapely.points([x[2] for x in E]); T = shapely.STRtree(P); used = set(); merged = []
        for k, (i, _e, p, d) in enumerate(E):
            if i in used:
                continue
            best = None
            for j in T.query(P[k].buffer(gap_m)):
                i2, e2, p2, d2 = E[j]
                if i2 == i or i2 in used:
                    continue
                v = p2 - p; L = np.linalg.norm(v)
                if L > gap_m or np.dot(d, d2) > -np.cos(np.radians(max_ang)):
                    continue                              # ends must face each other
                if L > 1 and (np.dot(v / L, d) < np.cos(np.radians(max_ang)) and abs(d[0] * v[1] - d[1] * v[0]) > max_lat):
                    continue                              # target is off to the side
                if best is None or L < best[0]:
                    best = (L, i2, e2)
            if best is None:
                continue
            _, i2, e2 = best
            a = list(items[i]["geom"].coords); b = list(items[i2]["geom"].coords)
            if e == 0: a = a[::-1]                       # a now ends at the joining end
            if e2 == -1: b = b[::-1]                     # b now starts at the joining end
            g = LineString(a + b)
            L1, L2 = items[i]["geom"].length, items[i2]["geom"].length
            pr = dict(items[i]["props"] if L1 >= L2 else items[i2]["props"])
            pr["merged_parts"] = (items[i]["props"].get("merged_parts") or 1) + (items[i2]["props"].get("merged_parts") or 1)
            merged.append(dict(items[i], geom=g, props=pr)); used.update((i, i2)); joins += 1
        if not merged:
            break
        items = [it for k, it in enumerate(items) if k not in used] + merged
    return items, joins


def _offroad_corridors(items, buf=20.0, max_ang=20.0, bin_m=20.0, max_gap=120.0, max_spread=8.0):
    """Redraw a cluster of off-road lidar dashes (and the gap fills between them) that run along one
    corridor as one smooth line. Members must lie within `buf` m of each other and point the same way, so
    parallel circuits in one corridor become ONE line along the corridor's centre.
    Points are binned every bin_m m along the cluster's main axis and the median sideways position is used.
    A cluster is redrawn only if its points stay within a narrow band around that binned centre line
    (RMS <= max_spread m), which allows gentle bends and parallel circuits but not crossing lines.
    Bent clusters are left to _chain_offroad. Breaks longer than max_gap m stay breaks."""
    def dirv(g):
        a = np.array(g.coords[0]); b = np.array(g.coords[-1]); v = b - a; n = np.linalg.norm(v)
        return v / n if n > 0 else None
    off = [i for i, it in enumerate(items) if it["standard"] and it["geom"].geom_type == "LineString"
           and ((it["role"] == "lidar" and it["props"].get("lidar_kind") == "off_road")
                or (it["role"] == "fill" and not it["props"].get("merged_parts")))]
    if len(off) < 2:
        return items, 0
    G = [items[i]["geom"] for i in off]; D = [dirv(g) for g in G]; T = shapely.STRtree(G)
    isfill = [items[i]["role"] == "fill" for i in off]
    parent = list(range(len(off)))
    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]; a = parent[a]
        return a
    for k, g in enumerate(G):
        if D[k] is None:
            continue
        for j in T.query(g.buffer(buf)):
            if j <= k or D[j] is None or G[j].distance(g) > buf:
                continue
            if abs(np.dot(D[k], D[j])) < np.cos(np.radians(max_ang)) and not (isfill[k] or isfill[j]):
                continue
            parent[find(k)] = find(j)
    comp = {}
    for k in range(len(off)):
        comp.setdefault(find(k), []).append(k)
    used, new, n = set(), [], 0
    for mem in comp.values():
        lid = [k for k in mem if not isfill[k]]
        if len(lid) < 2:
            continue
        pts = np.array([q.coords[0] for k in mem for q in
                        [G[k].interpolate(t) for t in np.arange(0, G[k].length + 0.1, 5.0)]])
        c = pts.mean(0); U, S, Vt = np.linalg.svd(pts - c, full_matrices=False)
        ax = Vt[0]; nrm = np.array([-ax[1], ax[0]])
        s = (pts - c) @ ax; o = (pts - c) @ nrm
        b = np.floor((s - s.min()) / bin_m).astype(int)
        med = {x: np.median(o[b == x]) for x in set(b)}
        res = o - np.array([med[x] for x in b])
        if np.sqrt(np.mean(res ** 2)) > max_spread:
            continue
        bins = sorted(set(b)); runs = [[bins[0]]]
        for x in bins[1:]:
            (runs[-1].append(x) if (x - runs[-1][-1]) * bin_m <= max_gap else runs.append([x]))
        lines = []
        for r in runs:
            xs = []
            for x in range(r[0], r[-1] + 1):
                m = b == x
                if m.any():       # centre of the band (mid-point of parallel circuits)
                    xs.append((np.median(s[m]), (np.percentile(o[m], 10) + np.percentile(o[m], 90)) / 2))
            if len(xs) < 2:
                continue
            xs = np.array(xs); xs[:, 0] = np.clip(xs[:, 0], s.min(), s.max())
            xs[0, 0] = s[b == r[0]].min(); xs[-1, 0] = s[b == r[-1]].max()
            if len(xs) >= 5:      # smooth the sideways position over ~100 m; ends follow their neighbours
                k = np.ones(5) / 5; pad = np.pad(xs[:, 1], 2, mode="edge")
                sm = np.convolve(pad, k, mode="valid"); sm[0], sm[-1] = sm[1], sm[-2]; xs[:, 1] = sm
            elif len(xs) >= 3:
                xs[1:-1, 1] = (xs[:-2, 1] + 2 * xs[1:-1, 1] + xs[2:, 1]) / 4
            xy = c + np.outer(xs[:, 0], ax) + np.outer(xs[:, 1], nrm)
            g = LineString(xy).simplify(2.0)
            if g.length >= 20:
                lines.append(g)
        if not lines:
            continue
        main = max(lid, key=lambda k: G[k].length)
        pr = _merge_props([items[off[k]]["props"] for k in lid], ["lidar"] * len(lid), [G[k].length for k in lid])
        pr["lidar_kind"] = "off_road"; pr["merged_parts"] = len(mem)
        for g in lines:
            new.append(dict(items[off[main]], geom=g, props=dict(pr)))
        used.update(off[k] for k in mem); n += 1
    return [it for i, it in enumerate(items) if i not in used] + new, n


def road_bridge(items, road_list, max_gap=400.0, max_gap_supported=800.0, max_off_diff=6.0, min_run_m=300.0,
                min_share=0.4, min_piece=30.0, min_straight=0.85, support_buf=15.0, support_share=0.1, poles=None,
                pole_spacing=200.0, max_gap_poles=1200.0):
    """Road-corridor bridge: fill longer gaps in a line that obviously continues along one road.

    Uses all lidar lines (standard and low_review), gap fills and OSM lines that run along a road axis.
    On each axis and side, pieces at about the same offset (within `max_off_diff`) whose gaps are at most
    `max_gap_supported` form a run. A run qualifies when its detected length is at least `min_run_m` and at least
    `min_share` of its span. Inside a qualifying run, each gap between consecutive pieces is bridged when
      - it is at most `max_gap`, or at most `max_gap_supported` with lidar support inside it (any lidar line,
        including low_review, covering >= `support_share` of the bridge within `support_buf` m);
      - at least one side is lidar (gaps between two OSM lines are left as mapped);
      - the road between the two ends is fairly straight (chord / road length >= `min_straight`);
      - no line on the other side of the road overlaps the gap (that is a crossing, not a gap).
    Bridges are new gap-fill items, gap_fill_class 'road_bridge': standard when both ends are standard
    (standard lidar, standard fill or OSM), else low_review. Their ends are snapped onto the two pieces."""
    axes = _axes(road_list)
    if not axes:
        return items, {}
    tree = shapely.STRtree(axes)
    pcs = []   # axis, s0, s1, off, item idx, part geom, standard, role
    for i, it in enumerate(items):
        if it["role"] not in ("lidar", "fill", "osm"):
            continue
        for p in getattr(it["geom"], "geoms", [it["geom"]]):
            if p.geom_type != "LineString" or p.length < min_piece:
                continue
            f = _fit(p, axes, tree)
            if f is not None:
                pcs.append((f[0], f[1], f[2], f[3], i, p, it["standard"], it["role"]))
    lid_idx = [i for i, it in enumerate(items) if it["role"] == "lidar"]
    lid_geoms = [items[i]["geom"] for i in lid_idx]
    LT = shapely.STRtree(lid_geoms) if lid_geoms else None
    by = {}
    for pc in pcs:
        by.setdefault(pc[0], []).append(pc)
    ALLT = shapely.STRtree([it["geom"] for it in items])
    new = []; st = dict(bridges=0, bridges_standard=0, bridge_km=0.0, bridges_supported=0, bridges_skipped_duplicate=0)
    for a, P in by.items():
        ax = axes[a]
        for side in (1, -1):
            S = sorted([pc for pc in P if np.sign(pc[3]) == side], key=lambda x: x[1])
            other = [pc for pc in P if np.sign(pc[3]) == -side]
            # runs
            runs = []
            for pc in S:
                if runs:
                    r = runs[-1]; off = float(np.median([m[3] for m in r]))
                    if pc[1] - max(m[2] for m in r) <= max_gap_supported and abs(pc[3] - off) <= max_off_diff:
                        r.append(pc); continue
                runs.append([pc])

            def qualifies(r):
                span = max(m[2] for m in r) - r[0][1]
                det = sum(b - a_ for a_, b in _merge_iv([[m[1], m[2]] for m in r], 0.5))
                return det >= min_run_m and det >= min_share * span
            # chains: qualifying runs; with poles, consecutive qualifying runs at the same offset are chained too,
            # and the gap between them may be bridged only on pole evidence
            chains = []
            prev_q = False
            for r in runs:
                q = qualifies(r)          # a single piece of min_run_m or more qualifies too
                if q and prev_q and poles is not None and chains:
                    last = chains[-1][-1][0]
                    if r[0][1] - last[2] <= max_gap_poles and abs(r[0][3] - last[3]) <= max_off_diff:
                        chains[-1].append((r[0], True)); chains[-1].extend((m, False) for m in r[1:])
                        prev_q = True; continue
                if q:
                    chains.append([(m, False) for m in r])
                prev_q = q
            for ch in chains:
                if len(ch) < 2:
                    continue
                reach = ch[0][0]
                for pc, pole_only in ch[1:]:
                    lo, hi = reach[2], pc[1]
                    gap = hi - lo
                    nxt = pc if pc[2] > reach[2] else reach
                    if gap <= 3.0 or (reach[7] == "osm" and pc[7] == "osm"):
                        reach = nxt; continue
                    if gap > (max_gap_poles if pole_only else max_gap_supported):
                        reach = nxt; continue
                    # crossing: something on the other side covers the gap
                    if any(min(o[2], hi) - max(o[1], lo) > 0.5 * gap for o in other):
                        reach = nxt; continue
                    seg = substring(ax, lo, hi)
                    if seg.length <= 0 or Point(seg.coords[0]).distance(Point(seg.coords[-1])) < min_straight * seg.length:
                        reach = nxt; continue
                    off = (reach[3] + pc[3]) / 2
                    g = _draw(ax, lo, hi, off)
                    if g is None:
                        reach = nxt; continue
                    sup = 0.0
                    inner = substring(g, support_buf + 5, g.length - support_buf - 5) if g.length > 2 * support_buf + 20 else None
                    if LT is not None and inner is not None and inner.length > 0:
                        B = inner.buffer(support_buf)
                        near = [lid_geoms[j] for j in LT.query(B) if lid_idx[j] not in (reach[4], pc[4])]
                        if near:
                            sup = unary_union(near).intersection(B).length / inner.length
                    npol = _poles_along(poles, inner if inner is not None else g)
                    # poles along the gap (OSM / Mapillary): at least one per `pole_spacing` m of gap, and at least 2
                    pole_ok = npol >= max(2, int(gap // pole_spacing))
                    supported = sup >= support_share or pole_ok
                    # skip a bridge that mostly runs beside a line already there (e.g. one drawn along another road name)
                    if inner is not None and inner.length > 0:
                        B2 = inner.buffer(8.0)
                        dup = [items[j]["geom"] for j in ALLT.query(B2) if j not in (reach[4], pc[4])]
                        if dup and unary_union(dup).intersection(B2).length > 0.5 * inner.length:
                            st["bridges_skipped_duplicate"] += 1; reach = nxt; continue
                    if gap > max_gap and not supported:
                        reach = nxt; continue
                    if (gap > max_gap_supported or pole_only) and not pole_ok:
                        reach = nxt; continue
                    # snap the bridge ends onto the two pieces
                    cs = list(g.coords)
                    cs[0] = nearest_points(reach[5], Point(cs[0]))[0].coords[0]
                    cs[-1] = nearest_points(pc[5], Point(cs[-1]))[0].coords[0]
                    g = LineString(cs)
                    std = bool(reach[6] and pc[6]) or (pole_ok and bool(reach[6] or pc[6]))
                    new.append(dict(role="fill", standard=std, geom=g, props=dict(
                        county=items[reach[4]]["props"].get("county"), source="Gap fill", confidence="standard" if std else "low_review",
                        power_type="distribution (inferred)", lidar_wire_cover=None, lidar_contrast=None, gap_fill=1, gap_fill_class="road_bridge",
                        gap_evidence=f"same line on both sides along the road; gap {gap:.0f} m" + (f"; lidar support {sup:.0%}" if sup >= support_share else "")
                        + (f"; {npol} poles along the gap (OSM/Mapillary)" if npol else ""))))
                    st["bridges_pole_supported"] = st.get("bridges_pole_supported", 0) + int(pole_ok)
                    st["bridges"] += 1; st["bridges_standard"] += std; st["bridge_km"] += g.length / 1000; st["bridges_supported"] += supported
                    reach = nxt
    return items + new, st


def merge_simple_chains(items, tol=2.0, gap_tol=8.0, max_ang=30.0):
    """Combine pieces that continue end to end with nothing else touching where they meet.

    Lidar lines, gap fills and road bridges (not OSM lines) are linked at a shared end point (ends within `tol` m,
    or up to `gap_tol` m apart when both pieces point at each other within `max_ang` degrees) only when exactly two
    such ends meet there and no other line of any kind touches that point. Each linked group
    becomes one feature. Its confidence is the confidence of the larger part of its detected length (gap fills count
    by their own confidence); `merged_parts` adds up the pieces, and `gap_evidence` lists the km by kind."""
    elig = [i for i, it in enumerate(items) if it["role"] in ("lidar", "fill") and it["geom"].geom_type == "LineString"
            and it["geom"].length > 0]
    if len(elig) < 2:
        return items, 0, 0
    ends = []  # (item idx, which end, point, outward unit direction)
    for i in elig:
        c = np.asarray(items[i]["geom"].coords)
        for e, (a, b) in ((0, (c[0], c[min(3, len(c) - 1)])), (1, (c[-1], c[max(-4, -len(c))]))):
            v = a - b; n = np.linalg.norm(v)
            ends.append((i, e, Point(a), v / n if n > 0 else v))
    ET = shapely.STRtree([e[2] for e in ends])
    GT = shapely.STRtree([it["geom"] for it in items])
    parent = {i: i for i in elig}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    node_of = {}
    used = set()
    cand = []
    for k, (i, _e, pt, d) in enumerate(ends):
        for j in ET.query(pt.buffer(gap_tol)):
            if j <= k:
                continue
            i2, e2, p2, d2 = ends[j]
            if i2 == i:
                continue
            dist = pt.distance(p2)
            if dist > gap_tol:
                continue
            if dist > tol:
                u = (np.asarray(p2.coords[0]) - np.asarray(pt.coords[0])) / dist
                ca = np.cos(np.radians(max_ang))
                if not (d @ u > ca and d2 @ -u > ca):
                    continue
            cand.append((dist, k, j))
    cand.sort()
    for dist, k, j in cand:
        if k in used or j in used:
            continue
        i1, e1, p1, _ = ends[k]; i2, e2, p2, _ = ends[j]
        # exactly two ends here: no third end near either point
        if any(m not in (k, j) and ends[m][0] not in (i1, i2) and (ends[m][2].distance(p1) <= max(tol, dist) or ends[m][2].distance(p2) <= max(tol, dist))
               for m in ET.query(shapely.LineString([p1, p2]).buffer(max(tol, dist)))):
            continue
        # no other line touches the junction
        J = shapely.LineString([p1, p2]) if dist > 0 else p1
        if any(j2 not in (i1, i2) and items[j2]["geom"].distance(J) <= tol for j2 in GT.query(J.buffer(tol))):
            continue
        if find(i1) == find(i2):
            continue
        parent[find(i1)] = find(i2)
        used.update((k, j))
        mid = ((p1.x + p2.x) / 2, (p1.y + p2.y) / 2)
        node_of[(i1, e1)] = mid; node_of[(i2, e2)] = mid
    groups = {}
    for i in elig:
        groups.setdefault(find(i), []).append(i)
    drop = set(); new = []; n_groups = 0; n_pieces = 0
    for g in groups.values():
        if len(g) < 2:
            continue
        lines = []
        km = {}
        for i in g:
            cs = list(items[i]["geom"].coords)
            if (i, 0) in node_of: cs[0] = node_of[(i, 0)]
            if (i, 1) in node_of: cs[-1] = node_of[(i, 1)]
            ln = LineString(cs); lines.append(ln)
            it = items[i]
            src = str(it["props"].get("source") or "")
            base = "satellite" if src.startswith("Satellite") else ("gap fill" if it["role"] == "fill" else "lidar")
            kind = base + (" standard" if it["standard"] else " low_review")
            km[kind] = km.get(kind, 0.0) + ln.length / 1000
        m = linemerge(lines)
        if m.geom_type != "LineString":
            continue
        std_km = sum(v for k, v in km.items() if k.endswith(" standard"))
        low_km = sum(v for k, v in km.items() if k.endswith("low_review"))
        lid_km = sum(v for k, v in km.items() if k.startswith("lidar"))
        base = max(g, key=lambda i: (items[i]["role"] == "lidar", items[i]["geom"].length))
        std = std_km >= low_km
        props = dict(items[base]["props"])
        srcs = []
        for k in ("lidar", "satellite", "gap fill"):
            if any(x.startswith(k) for x in km):
                srcs.append({"lidar": "Lidar (USGS 3DEP)", "satellite": "Satellite Analysis", "gap fill": "gap fill"}[k])
        props.update(confidence="standard" if std else "low_review",
                     source=props.get("source") if len(srcs) == 1 and srcs[0] != "gap fill" else
                     (" + ".join(srcs) if srcs != ["gap fill"] else "Gap fill"),
                     merged_parts=sum(int(items[i]["props"].get("merged_parts") or 1) for i in g),
                     gap_fill=0 if lid_km > 0 else 1,
                     gap_fill_class="combined" if lid_km < m.length / 1000 - 1e-6 else props.get("gap_fill_class"),
                     gap_evidence="combined line, km by kind: " + "; ".join(f"{k} {v:.2f}" for k, v in sorted(km.items())))
        new.append(dict(role="lidar" if lid_km > 0 else "fill", standard=std, geom=m, props=props))
        drop.update(g); n_groups += 1; n_pieces += len(g)
    return [it for i, it in enumerate(items) if i not in drop] + new, n_groups, n_pieces


def resolve_side_overlaps(items, road_list, evidence, min_ov=20.0, max_ov=400.0, max_lat=20.0, max_dup_len=300.0,
                          ev_buf=4.0, town_r=120.0, max_other_roads=3):
    """Two lines on opposite sides of one road that overlap side by side are usually one line seen twice.

    For lidar / fill lines fitted to the same road axis on opposite sides, at most `max_lat` m apart:
      - staggered (one comes in from one end, the other carries on past the other end) with an overlap of
        `min_ov`..`max_ov` m: the line switches sides. The side with more lidar evidence inside the overlap keeps it
        (standard lidar 1.0 per m, low_review 0.6, fills 0.2, from the pieces before combining); the other line is cut
        back to where the overlap starts, and a short crossing joins the two ends (gap_fill_class 'side_switch').
      - contained (one lies within the other's stretch, on either side of the road) and no longer than
        `max_dup_len`: if it has less evidence per metre, it is dropped as a duplicate.
    Only rural stretches are changed: where more than `max_other_roads` other roads come within `town_r` m of the
    overlap, it is a street grid, and both sides of a street often carry a line, so nothing is changed."""
    axes = _axes(road_list)
    if not axes:
        return items, {}
    tree = shapely.STRtree(axes)
    W = {("lidar", True): 1.0, ("lidar", False): 0.6, ("fill", True): 0.2, ("fill", False): 0.2}
    ev = [(e["geom"], W.get((e["role"], e["standard"]), 0)) for e in evidence if e["role"] in ("lidar", "fill")]
    EVT = shapely.STRtree([g for g, _ in ev])

    def score(seg):
        if seg is None or seg.length <= 0:
            return 0.0
        B = seg.buffer(ev_buf)
        return sum(w * g.intersection(B).length for j in EVT.query(B) for g, w in [ev[j]]) / seg.length

    fits = {}
    for i, it in enumerate(items):
        if it["role"] in ("lidar", "fill") and it["geom"].geom_type == "LineString" and it["geom"].length >= 30:
            f = _fit(it["geom"], axes, tree)
            if f is not None:
                fits[i] = f
    by = {}
    for i, f in fits.items():
        by.setdefault(f[0], []).append(i)

    def cut(line, ax, s_from, s_to):
        """part of `line` between axis stations s_from..s_to"""
        d0 = line.project(ax.interpolate(s_from)); d1 = line.project(ax.interpolate(s_to))
        return substring(line, min(d0, d1), max(d0, d1))

    drop = set(); geom_new = {}; new = []; st = dict(side_switches=0, side_dups_dropped=0, side_skipped_town=0)
    for a, idx in by.items():
        ax = axes[a]
        idx = sorted(idx, key=lambda i: fits[i][1])
        for x in range(len(idx)):
            for y in range(x + 1, len(idx)):
                i, j = idx[x], idx[y]
                if i in drop or j in drop or i in geom_new or j in geom_new:
                    continue
                _, a0, a1, oa = fits[i]; _, b0, b1, ob = fits[j]
                same_side = np.sign(oa) == np.sign(ob)
                if abs(oa - ob) > max_lat or (same_side and abs(oa - ob) < 2.0):
                    continue
                o0, o1 = max(a0, b0), min(a1, b1)
                if o1 - o0 < min_ov:
                    continue
                # rural only: in a street grid both sides of a street often carry a line
                mid = ax.interpolate((o0 + o1) / 2)
                if sum(1 for k in tree.query(mid.buffer(town_r)) if k != a and axes[k].distance(mid) <= town_r) > max_other_roads:
                    st["side_skipped_town"] += 1
                    continue
                gi, gj = items[i]["geom"], items[j]["geom"]
                si, sj = score(cut(gi, ax, o0, o1)), score(cut(gj, ax, o0, o1))
                inside_i = a0 >= b0 - 10 and a1 <= b1 + 10
                inside_j = b0 >= a0 - 10 and b1 <= a1 + 10
                if inside_i or inside_j:
                    small, big, ss, sb = (i, j, si, sj) if (a1 - a0) <= (b1 - b0) else (j, i, sj, si)
                    if items[small]["geom"].length <= max_dup_len and ss < sb:
                        drop.add(small); st["side_dups_dropped"] += 1
                    continue
                if o1 - o0 > max_ov or same_side:
                    continue
                # staggered: `first` covers the start of the overlap, `second` carries on past its end
                first, second = (i, j) if a0 < b0 else (j, i)
                s_first, s_second = (si, sj) if first == i else (sj, si)
                gf, gs = items[first]["geom"], items[second]["geom"]
                f0 = min(fits[first][1], fits[first][2]); s1_ = max(fits[second][1], fits[second][2])
                if s_first >= s_second:   # first keeps the overlap; second is cut back to start at o1
                    keep_f, keep_s = gf, cut(gs, ax, o1, s1_)
                else:                     # second keeps it; first is cut back to end at o0
                    keep_f, keep_s = cut(gf, ax, f0, o0), gs
                if keep_f.length < 1 or keep_s.length < 1:
                    continue
                # the crossing joins the facing ends
                ef = min((Point(keep_f.coords[0]), Point(keep_f.coords[-1])), key=lambda p: abs(ax.project(p) - (o1 if s_first >= s_second else o0)))
                es = min((Point(keep_s.coords[0]), Point(keep_s.coords[-1])), key=lambda p: abs(ax.project(p) - (o1 if s_first >= s_second else o0)))
                geom_new[first] = keep_f; geom_new[second] = keep_s
                std = bool(items[first]["standard"] and items[second]["standard"])
                if ef.distance(es) > 0.5:
                    new.append(dict(role="fill", standard=std, geom=LineString([ef, es]), props=dict(
                        county=items[first]["props"].get("county"), source="Gap fill", confidence="standard" if std else "low_review",
                        power_type="distribution (inferred)", gap_fill=1, gap_fill_class="side_switch",
                        gap_evidence=f"line switches sides of the road; {o1 - o0:.0f} m side-by-side overlap resolved to the side with more lidar")))
                st["side_switches"] += 1
    out = []
    for k, it in enumerate(items):
        if k in drop:
            continue
        if k in geom_new:
            it = dict(it); it["geom"] = geom_new[k]
        out.append(it)
    return out + new, st


def corridor_bridge(items, road_list, max_gap=600.0, max_gap_long=1000.0, long_piece=300.0, max_ang=10.0, max_lat=15.0,
                    min_piece=50.0, min_pair=200.0, road_d=None, dup_buf=8.0, poles=None, pole_spacing=200.0):
    """Join collinear pieces of a straight line: a line broken into dashes, on a road or across open country.

    Lidar / fill pieces (incl. satellite lines in Nevada) are joined end to end when the two pieces point at each other
    within `max_ang` degrees, the second piece lies within `max_lat` m of the first one's line, each piece is at least
    `min_piece` m and together at least `min_pair` m, and the gap is at most `max_gap` m (`max_gap_long` m when both
    pieces are at least `long_piece` m). This works across road records that the road-based bridge cannot link
    (a name change, unnamed segments). No bridge where another line crosses the gap or already runs along it.
    The bridge is a straight gap fill, gap_fill_class 'corridor_bridge'."""
    axes = _axes(road_list)
    RT = shapely.STRtree(axes) if axes else None
    E = []
    for i, it in enumerate(items):
        g = it["geom"]
        if it["role"] not in ("lidar", "fill") or g.geom_type != "LineString" or g.length < min_piece:
            continue
        if road_d and RT is not None and any(axes[k].distance(g) <= road_d for k in RT.query(g.buffer(road_d))):
            continue
        c = np.asarray(g.coords)
        for e, (a, b) in ((0, (c[0], g.interpolate(min(50.0, g.length)).coords[0])),
                          (1, (c[-1], g.interpolate(max(g.length - 50.0, 0)).coords[0]))):
            v = np.asarray(a) - np.asarray(b); n = np.linalg.norm(v)
            if n > 0:
                E.append((i, e, np.asarray(a), v / n))
    if len(E) < 2:
        return items, 0, 0.0
    PT = shapely.STRtree([Point(e[2]) for e in E])
    GT = shapely.STRtree([it["geom"] for it in items])
    ca = np.cos(np.radians(max_ang))
    cand = []
    for k, (i, _e, p, d) in enumerate(E):
        for j in PT.query(Point(p), predicate="dwithin", distance=max_gap_long):
            if j <= k:
                continue
            i2, e2, p2, d2 = E[j]
            if i2 == i:
                continue
            w = p2 - p; L = np.linalg.norm(w)
            lim = max_gap_long if min(items[i]["geom"].length, items[i2]["geom"].length) >= long_piece else max_gap
            if L < 5 or L > max_gap_long:
                continue
            u = w / L
            if d @ u < ca or d2 @ -u < ca:
                continue
            if abs(d[0] * w[1] - d[1] * w[0]) > max_lat:
                continue
            if items[i]["geom"].length + items[i2]["geom"].length < min_pair:
                continue
            # the pole count is the expensive check, so it runs last
            if L > lim and _poles_along(poles, LineString([p, p2])) < max(2, int(L // pole_spacing)):
                continue
            cand.append((L, k, j))
    cand.sort()
    used = set(); new = []; km = 0.0
    for L, k, j in cand:
        if k in used or j in used:
            continue
        i, _, p, _ = E[k]; i2, _, p2, _ = E[j]
        seg = LineString([p, p2])
        mid = substring(seg, 3, L - 3) if L > 10 else seg
        if any(m not in (i, i2) and items[m]["geom"].intersects(mid.buffer(1.0)) for m in GT.query(mid.buffer(1.0))):
            continue
        Bd = mid.buffer(dup_buf)
        if any(m not in (i, i2) and items[m]["geom"].intersection(Bd).length > 0.5 * mid.length for m in GT.query(Bd)):
            continue
        npol = _poles_along(poles, mid)
        pole_ok = npol >= max(2, int(L // pole_spacing))
        std = bool(items[i]["standard"] and items[i2]["standard"]) or (pole_ok and bool(items[i]["standard"] or items[i2]["standard"]))
        new.append(dict(role="fill", standard=std, geom=seg, props=dict(
            county=items[i]["props"].get("county"), source="Gap fill", confidence="standard" if std else "low_review",
            power_type="distribution (inferred)", gap_fill=1, gap_fill_class="corridor_bridge",
            gap_evidence=f"straight line broken into collinear pieces; gap {L:.0f} m" + (f"; {npol} poles along the gap (OSM/Mapillary)" if npol else ""))))
        used.update((k, j)); km += L / 1000
    return items + new, len(new), round(km, 1)
