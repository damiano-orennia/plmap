"""Frontier expansion (used with tile_selection: populated).

Distribution lines leave towns along roads and across fields. When a detected line runs to the edge of the
processed area, the tile it would enter next is added, and the process repeats until no line runs off the
edge. In Nevada this converged in 3 rounds (about 140, then 13, then 28 tiles).
"""
import glob
import json
import logging
import os
import pickle

import numpy as np
from shapely.geometry import LineString

from . import plan as planmod

log = logging.getLogger("plmap")


def frontier_tiles(cfg, cty):
    S = cfg.tile_size_m; key = cty["key"]
    td = os.path.dirname(cfg.cdir(key, "tiles", "x"))
    done = {tuple(map(int, os.path.basename(f)[:-5].split("_"))) for f in glob.glob(td + "/*.json")}
    county, _ = planmod.county_tiles(cfg, cty); county = set(county)
    hc = cfg.thresholds["high_conductor_m"]; ends = []
    fn = cfg.cdir(key, "lines_final.pkl")
    if os.path.exists(fn):
        K = pickle.load(open(fn, "rb"))
        if len(K):
            ends += [g for g, h in zip(K.geom, K.hag) if (h or 0) <= hc]
    for f in glob.glob(td + "/*.json"):
        for ln in json.load(open(f)).get("lines", []):
            if ln.get("cover", 0) >= 0.3 and ln.get("contrast", 0) >= 6 and 5 <= (ln.get("hag_med") or 0) <= hc:
                g = LineString(ln["coords"])
                if g.length >= 60:
                    ends.append(g)
    new = set()
    for g in ends:
        if g.length < 20:
            continue
        cs = np.array(g.coords)
        for p0, p1 in ((cs[0], np.array(g.interpolate(15).coords[0])), (cs[-1], np.array(g.interpolate(g.length - 15).coords[0]))):
            u = p0 - p1; n = np.linalg.norm(u)
            if n == 0:
                continue
            q = p0 + u / n * 60; k = (int(q[0] // S), int(q[1] // S))
            if k not in done and k in county:
                new.add(k)
    log.info("%s frontier: %d new tiles", key, len(new))
    return new
