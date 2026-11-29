"""State-level geometry steps after the counties are combined: clip to the processed area, label by location,
and turn the lines into a network (T-junction snapping, node/edge table, connected groups).

Why: lines were drawn county by county and piece by piece, so most line ends stopped a few metres short of the line
they feed (88 % of ends had no other line within 5 m in PA v31). Snapping those ends and splitting lines at the
junctions gives a node/edge network that can be traced (connected groups, dangling ends), and a `network_id` per
feature.

All work is in CONUS Albers (EPSG:5070, metres). Features are GeoJSON-like dicts in WGS84, as in package.py.
"""
import collections
import logging

import numpy as np
import shapely
import shapely.ops
from scipy.spatial import cKDTree
from shapely.geometry import LineString, MultiLineString, mapping, shape

from .geo import tf, transform

log = logging.getLogger("plmap")
_T = tf(4326, 5070).transform
_B = tf(5070, 4326).transform


def _to_albers(feats):
    return [transform(_T, shape(f["geometry"])) for f in feats]


def _write(f, g):
    f["geometry"] = mapping(shapely.set_precision(transform(_B, g), 1e-7))


def clip_to_counties(feats, ctys, min_m=5.0, frozen=frozenset()):
    """Clip lines to the processed counties and label each by the county holding most of its length.

    Tiles on a county edge are processed whole, so lines reach up to a tile (600 m) past the boundary. Inside other
    processed counties that is handled by the cross-county de-duplication; past the edge of the processed area the
    piece is cut off (that county's own run will draw it). Pieces and features shorter than `min_m` are dropped.
    Features whose line_id is in `frozen` (a base release) were clipped and labelled when that release was made and are
    kept as they are. Returns (features, stats)."""
    keys = [c["key"] for c in ctys]
    P = [transform(_T, c["geom"]) for c in ctys]; PT = shapely.STRtree(P)
    for p in P:
        shapely.prepare(p)
    area = shapely.union_all(P); shapely.prepare(area)
    G = _to_albers(feats)
    own = {k: i for i, k in enumerate(keys)}
    out, st = [], collections.Counter()
    for f, g in zip(feats, G):
        if f["properties"].get("line_id") in frozen:
            out.append(f); continue
        lab = f["properties"].get("county")
        i = own.get(lab)
        if i is not None and P[i].covers(g):           # the common case: wholly inside its own county
            if g.length >= min_m:
                out.append(f)
            else:
                st["short_dropped"] += 1
            continue
        if not area.covers(g):
            g2 = g.intersection(area)
            parts = [q for q in getattr(g2, "geoms", [g2]) if q.geom_type == "LineString" and q.length >= min_m]
            if not parts:
                st["outside_dropped"] += 1; continue
            st["clipped"] += 1; st["clipped_km"] += (g.length - sum(q.length for q in parts)) / 1000
            g = MultiLineString([list(q.coords) for q in parts]); _write(f, g)
        if g.length < min_m:
            st["short_dropped"] += 1; continue
        hits = PT.query(g)
        best = max(hits, key=lambda j: P[j].intersection(g).length) if len(hits) else None
        if best is not None and keys[best] != lab:
            f["properties"]["county"] = keys[best]; st["relabelled"] += 1
        out.append(f)
    st = {k: round(v, 1) if isinstance(v, float) else v for k, v in st.items()}
    log.info("clip to processed counties: %s", st)
    return out, st


def _uf(n):
    par = np.arange(n)

    def find(a):
        r = a
        while par[r] != r:
            r = par[r]
        while par[a] != r:
            par[a], a = r, par[a]
        return r

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            par[ra] = rb
    return find, union


def build(feats, snap_m=25.0, touch_m=5.0, max_turn_deg=60.0, reach_m=60.0, reach_turn_deg=30.0, frozen=frozenset()):
    """Snap line ends onto nearby lines, split at junctions, and return (features, nodes, edges, stats).

    Snapping: a line end with no other line within 0.05 m is moved onto the nearest point of another line when that
    point is within `touch_m` (any direction: overshoots and small gaps), or within `snap_m` and no more than
    `max_turn_deg` off the line's own direction at that end (a tap stopping short of the line it feeds), or - for a
    standard line meeting another standard line - within `reach_m` straight ahead (no more than `reach_turn_deg` off its
    direction: the last span before a junction that the lidar missed). The end gets
    one extra vertex; the line it meets is split there in the edge table (not in the features).
    Nodes: line ends and junctions, merged within 0.2 m. Edges: the pieces of each line between nodes, given as the
    feature, its part and the start/end distance along that part in EPSG:5070 metres (shapely.ops.substring rebuilds
    the geometry; see tools/network_edges.py).
    Each feature gets network_id (its connected group) and network_km (the group's length).
    Features whose line_id is in `frozen` (a base release) were snapped when that release was made: an end of such a
    feature only snaps onto a feature that is not frozen (a newly added county), so a rebuild does not move them again."""
    G = _to_albers(feats)
    parts = [[list(p.coords) for p in g.geoms] for g in G]
    T = shapely.STRtree(G)
    ends = [(k, pi, e) for k, ps in enumerate(parts) for pi in range(len(ps)) for e in (0, -1)]
    EP = shapely.points([parts[k][pi][e] for k, pi, e in ends])
    a, b = T.query(EP, predicate="dwithin", distance=max(snap_m, reach_m))
    cand = collections.defaultdict(list)
    fz = [f["properties"].get("line_id") in frozen for f in feats]
    for i, j in zip(a, b):
        if ends[i][0] != j:
            cand[i].append(j)
    cos_max = np.cos(np.radians(max_turn_deg)); cos_reach = np.cos(np.radians(reach_turn_deg))
    std = [f["properties"].get("confidence") == "standard" for f in feats]
    junction = collections.defaultdict(list)        # feature -> points (x, y) where another line ends on it
    nsnap, ntouch = 0, 0; moved = set()
    for i, js in cand.items():
        k, pi, e = ends[i]; p = shapely.points(parts[k][pi][e]); c = parts[k][pi]
        d = np.array([G[j].distance(p) for j in js])
        if d.min() <= 0.05:
            j = js[int(np.argmin(d))]; junction[j].append(shapely.ops.nearest_points(G[j], p)[0].coords[0]); ntouch += 1; continue
        if fz[k]:       # a frozen end already touching nothing frozen: it may only snap onto a new (not frozen) line
            keep = [o for o in range(len(js)) if not fz[js[o]]]
            js, d = [js[o] for o in keep], d[keep]
            if not js:
                continue
        tail = np.array(c[e]) - np.array(c[1] if e == 0 else c[-2]); tn = np.linalg.norm(tail)
        q = None
        for o in np.argsort(d):
            j, dj = js[o], d[o]
            if dj > max(snap_m, reach_m):
                break
            qq = shapely.ops.nearest_points(G[j], p)[0]
            if dj <= touch_m:
                q = qq; break
            v = np.array(qq.coords[0]) - np.array(c[e]); cosv = np.dot(tail, v) / (tn * np.linalg.norm(v)) if tn else -1
            if (dj <= snap_m and cosv >= cos_max) or (std[k] and std[j] and cosv >= cos_reach):
                q = qq; break
        if q is None:
            continue
        if e == 0:
            c.insert(0, q.coords[0])
        else:
            c.append(q.coords[0])
        junction[j].append(q.coords[0]); nsnap += 1; moved.add(k)
    # write snapped geometry back (frozen features only when one of their ends was snapped onto a new line)
    changed = {ends[i][0] for i in cand if not fz[ends[i][0]]} | moved
    for k in changed:
        G[k] = MultiLineString(parts[k]); _write(feats[k], G[k])
    # edges: split each part at the junction points that lie on it
    E = []          # (feature, x0y0, x1y1, length, part, start_m, end_m)
    for k, ps in enumerate(parts):
        jp = junction.get(k, [])
        for pi, c in enumerate(ps):
            ln = LineString(c)
            cuts = {0.0, ln.length}
            for xy in jp:
                pt = shapely.points(xy)
                if ln.distance(pt) <= 0.05:
                    cuts.add(float(ln.line_locate_point(pt)))
            cuts = sorted(cuts)
            for t0, t1 in zip(cuts[:-1], cuts[1:]):
                if t1 - t0 < 0.01:
                    continue
                E.append((k, ln.interpolate(t0).coords[0], ln.interpolate(t1).coords[0], t1 - t0, pi, t0, t1))
    # nodes: edge ends merged within 0.2 m
    XY = np.array([e[1] for e in E] + [e[2] for e in E])
    n = len(E)
    find, union = _uf(2 * n)
    for x, y in cKDTree(XY).query_pairs(0.2, output_type="ndarray"):
        union(x, y)
    root = np.array([find(i) for i in range(2 * n)])
    uniq, node = np.unique(root, return_inverse=True)
    deg = np.bincount(node, minlength=len(uniq))
    nfind, nunion = _uf(len(uniq))
    for i in range(n):
        nunion(node[i], node[n + i])
    comp = np.array([nfind(i) for i in range(len(uniq))])
    ckm = collections.defaultdict(float)
    for i, e in enumerate(E):
        ckm[comp[node[i]]] += e[3] / 1000
    # renumber groups by size (largest = 1)
    order = {c: r + 1 for r, (c, _) in enumerate(sorted(ckm.items(), key=lambda x: -x[1]))}
    fl = collections.defaultdict(lambda: collections.defaultdict(float))
    for i, e in enumerate(E):
        fl[e[0]][comp[node[i]]] += e[3]
    for k, f in enumerate(feats):
        if k in fl:
            c = max(fl[k], key=fl[k].get)
            f["properties"]["network_id"] = order[c]; f["properties"]["network_km"] = round(ckm[c], 2)
    first = {}
    for i in range(2 * n):
        first.setdefault(node[i], i)
    nodes = [dict(node_id=u + 1, xy=XY[first[u]], degree=int(deg[u]), network_id=order[comp[u]]) for u in range(len(uniq))]
    edges = [dict(edge_id=i + 1, feature=e[0], part=e[4], start_m=round(e[5], 2), end_m=round(e[6], 2), from_node=int(node[i] + 1),
                  to_node=int(node[n + i] + 1), length_m=round(e[3], 1), network_id=order[comp[node[i]]]) for i, e in enumerate(E)]
    log.info("network: %d ends snapped onto lines, %d already touching; %d nodes, %d edges, %d groups, largest %.1f km",
             nsnap, ntouch, len(nodes), len(edges), len(ckm), max(ckm.values()) if ckm else 0)
    return feats, nodes, edges, dict(snapped=nsnap, touching=ntouch, nodes=len(nodes), edges=len(edges), groups=len(ckm))


def county_stats(feats, touch_m=5.0):
    """Per county: share of line ends with no other line within touch_m, km in groups of 1 km or more (share), and the
    km of the county's lines that belong to its largest group. Measured on the final features."""
    G = _to_albers(feats); T = shapely.STRtree(G)
    ends = [(k, p.coords[e]) for k, g in enumerate(G) for p in g.geoms for e in (0, -1)]
    EP = shapely.points([e[1] for e in ends])
    a, b = T.query(EP, predicate="dwithin", distance=touch_m)
    con = np.zeros(len(ends), bool); own = np.array([ends[i][0] for i in a]) == b; con[a[~own]] = True
    s = collections.defaultdict(lambda: dict(ends=0, dangling=0, km=0.0, km_ge1=0.0, groups=collections.Counter()))
    for (k, _), c in zip(ends, con):
        d = s[feats[k]["properties"].get("county")]; d["ends"] += 1; d["dangling"] += not c
    for f, g in zip(feats, G):
        p = f["properties"]; d = s[p.get("county")]; km = g.length / 1000
        d["km"] += km; d["km_ge1"] += km if (p.get("network_km") or 0) >= 1 else 0
        d["groups"][p.get("network_id")] += km
    return {c: dict(dangling_end_share=round(d["dangling"] / max(d["ends"], 1), 3),
                    km_in_groups_ge_1km_share=round(d["km_ge1"] / max(d["km"], 1e-9), 3),
                    largest_group_km=round(max(d["groups"].values()) if d["groups"] else 0, 1)) for c, d in s.items()}


def write_tables(feats, nodes, edges, nodes_csv, edges_csv):
    """<STATE>_network_nodes.csv (node_id, lon, lat, degree, network_id) and <STATE>_network_edges.csv (edge_id, line_id,
    part, start_m, end_m, from_node, to_node, length_m, network_id, county, confidence)."""
    import csv
    xy = np.array([nd["xy"] for nd in nodes]) if nodes else np.zeros((0, 2))
    lon, lat = _B(xy[:, 0], xy[:, 1]) if len(xy) else ([], [])
    with open(nodes_csv + ".tmp", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["node_id", "lon", "lat", "degree", "network_id"])
        for nd, x, y in zip(nodes, lon, lat):
            w.writerow([nd["node_id"], f"{x:.7f}", f"{y:.7f}", nd["degree"], nd["network_id"]])
    with open(edges_csv + ".tmp", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["edge_id", "line_id", "part", "start_m", "end_m", "from_node", "to_node", "length_m", "network_id", "county", "confidence"])
        for e in edges:
            p = feats[e["feature"]]["properties"]
            w.writerow([e["edge_id"], p.get("line_id"), e["part"], e["start_m"], e["end_m"], e["from_node"], e["to_node"], e["length_m"],
                        e["network_id"], p.get("county"), p.get("confidence")])
    import os
    os.replace(nodes_csv + ".tmp", nodes_csv); os.replace(edges_csv + ".tmp", edges_csv)


def connectivity(G, tol=5.0):
    """Connectivity of geometries in metres (no snapping): (share of line ends with no other geometry within tol,
    share of length in connected groups under 1 km, largest group km). Groups join geometries within tol."""
    if not G:
        return 0.0, 0.0, 0.0
    T = shapely.STRtree(G)
    ends = [(k, p.coords[e]) for k, g in enumerate(G) for p in getattr(g, "geoms", [g]) for e in (0, -1)]
    a, b = T.query(shapely.points([e[1] for e in ends]), predicate="dwithin", distance=tol)
    own = np.array([ends[i][0] for i in a]) == b
    con = np.zeros(len(ends), bool); con[a[~own]] = True
    find, union = _uf(len(G))
    a, b = T.query(G, predicate="dwithin", distance=tol)
    for i, j in zip(a, b):
        if i < j:
            union(i, j)
    km = collections.defaultdict(float)
    for i, g in enumerate(G):
        km[find(i)] += g.length / 1000
    tot = sum(km.values())
    return 1 - con.mean(), sum(v for v in km.values() if v < 1) / tot, max(km.values())
