"""Audit a delivered state GeoJSON: the checks from the v31 review (Nov 2026), measured from the file alone.

usage:
  python tools/audit.py PA_power_lines.geojson [-c config/PA.yaml --done done.txt] [--json out.json]

Reports: IDs (null, duplicate), lidar_wire_cover values that repeat suspiciously, county label vs location,
connectivity (line ends with another line within 5 m, features touching nothing, km in connected groups under 1 km),
pole-chain share by county, and very short features. Lengths in EPSG:5070. With -c the state's county boundaries
are used for the label check (with --done, lines outside the listed counties count as outside the processed area).
"""
import argparse
import collections
import json
import os
import sys

import numpy as np
import shapely
from shapely.geometry import shape

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from plmap import config, inputs  # noqa: E402
from plmap.geo import tf, transform  # noqa: E402


def components(G, tol):
    """Connected groups of geometries that lie within tol of each other (union-find over an STRtree)."""
    n = len(G); par = np.arange(n)

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]; a = par[a]
        return a
    T = shapely.STRtree(G)
    a, b = T.query(G, predicate="dwithin", distance=tol)
    for i, j in zip(a, b):
        if i < j:
            ri, rj = find(i), find(j)
            if ri != rj:
                par[ri] = rj
    return np.array([find(i) for i in range(n)])


def audit(fn, cfg=None, done=None):
    F = json.load(open(fn))["features"]
    T = tf(4326, 5070).transform
    G = [transform(T, shape(f["geometry"])) for f in F]
    P = [f["properties"] for f in F]
    L = np.array([g.length for g in G])
    r = {"features": len(F), "km": round(L.sum() / 1000, 1)}
    ids = [p.get("line_id") for p in P]
    c = collections.Counter(i for i in ids if i)
    r["null_line_id"] = sum(i is None for i in ids)
    r["duplicate_line_id"] = sorted(k for k, v in c.items() if v > 1)
    wc = collections.Counter(p.get("lidar_wire_cover") for p in P if p.get("lidar_wire_cover") is not None)
    nwc = sum(wc.values())
    r["wire_cover_top_values"] = [(v, n, round(n / max(nwc, 1), 3)) for v, n in wc.most_common(3)]
    r["wire_cover_on_pole_chains"] = sum(p.get("lidar_kind") == "road_side_poles" and p.get("lidar_wire_cover") is not None for p in P)
    r["features_under_5m"] = int((L < 5).sum())
    # county label vs location
    if cfg is not None:
        polys = {k: transform(T, c["geom"]) for k, c in inputs.counties(cfg).items()}
        keys = list(polys); PT = shapely.STRtree([polys[k] for k in keys])
        mis = collections.Counter(); outside = collections.Counter(); mis_km = 0.0
        for g, p in zip(G, P):
            q = g.representative_point(); hit = [keys[j] for j in PT.query(q, predicate="within")]
            if not hit or (done and hit[0] not in done):
                outside[(p.get("county"), hit[0] if hit else None)] += 1; mis_km += g.length
            elif p.get("county") not in hit:
                mis[(p.get("county"), hit[0])] += 1; mis_km += g.length
        r["label_mismatch"] = sum(mis.values()) + sum(outside.values())
        r["label_mismatch_km"] = round(mis_km / 1000, 1)
        r["outside_processed_counties"] = {f"{a}->{b}": n for (a, b), n in outside.most_common(10)}
        r["label_mismatch_top"] = {f"{a}->{b}": n for (a, b), n in mis.most_common(6)}
    # connectivity
    ends = []
    for k, g in enumerate(G):
        for part in g.geoms:
            ends += [(k, part.coords[0]), (k, part.coords[-1])]
    EP = shapely.points([e[1] for e in ends]); TG = shapely.STRtree(G)
    a, b = TG.query(EP, predicate="dwithin", distance=5.0)
    own = np.array([ends[i][0] for i in a]) == b
    connected = np.zeros(len(ends), bool); connected[a[~own]] = True
    r["ends"] = len(ends); r["dangling_end_share"] = round(1 - connected.mean(), 3)
    comp = components(G, 5.0)
    size = collections.Counter(comp)
    r["features_touching_nothing"] = sum(1 for k in comp if size[k] == 1)
    ckm = collections.defaultdict(float)
    for k, length in zip(comp, L):
        ckm[k] += length
    r["km_in_groups_under_1km_share"] = round(sum(v for v in ckm.values() if v < 1000) / L.sum(), 3)
    r["largest_group_km"] = round(max(ckm.values()) / 1000, 1)
    # pole-chain share
    pc = collections.defaultdict(lambda: [0, 0])
    for p in P:
        pc[p.get("county")][0] += 1; pc[p.get("county")][1] += p.get("lidar_kind") == "road_side_poles"
    r["pole_chain_feature_share"] = round(sum(v[1] for v in pc.values()) / len(P), 3)
    r["pole_chain_share_by_county"] = {k: round(v[1] / v[0], 2) for k, v in sorted(pc.items(), key=lambda x: -x[1][1] / x[1][0])[:8]}
    return r


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("geojson"); ap.add_argument("-c", "--config"); ap.add_argument("--done"); ap.add_argument("--json")
    a = ap.parse_args()
    cfg = config.load(a.config) if a.config else None
    done = set(x for x in open(a.done).read().split() if not x.startswith("#")) if a.done else None
    res = audit(a.geojson, cfg, done)
    print(json.dumps(res, indent=1, default=str))
    if a.json:
        json.dump(res, open(a.json, "w"), indent=1, default=str)
