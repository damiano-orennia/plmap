"""Minimal reader for the USGS 3DEP Entwine Point Tile (EPT) datasets in the public AWS bucket.

No credentials are needed. Hierarchy JSON is cached on disk. Point data (.laz) is streamed, except octree nodes much
larger than a tile: every tile under such a node needs it, so it is cached on disk (`share_nodes`, see read_bbox).
In a Pennsylvania test about 20-30 % of the bytes a tile reads are such shared nodes.
Dataset coordinates are EPSG:3857 (Web Mercator); points are returned in the county's UTM CRS.
"""
import hashlib
import io
import json
import os
from concurrent.futures import ThreadPoolExecutor

import laspy
import numpy as np
import requests

from .geo import tf

_S = requests.Session()
_CFG = {"bucket": "https://s3-us-west-2.amazonaws.com/usgs-lidar-public/", "cache": None}
_meta = {}


def setup(bucket_url, cache_dir):
    _CFG["bucket"] = bucket_url
    _CFG["cache"] = cache_dir
    os.makedirs(cache_dir, exist_ok=True)


def _get(url, cache=False):
    fn = os.path.join(_CFG["cache"], hashlib.md5(url.encode()).hexdigest()) if (cache and _CFG["cache"]) else None
    if fn and os.path.exists(fn):
        return open(fn, "rb").read()
    err = None
    for _ in range(4):
        try:
            r = _S.get(url, timeout=120)
            if r.status_code == 404:
                r.raise_for_status()          # not transient: no retries
            r.raise_for_status()
            if fn:                      # atomic: several worker processes share the cache
                tmp = f"{fn}.{os.getpid()}.tmp"; open(tmp, "wb").write(r.content); os.replace(tmp, fn)
            return r.content
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 404:
                raise
            err = e
        except Exception as e:  # network hiccups are common on long runs
            err = e
    raise err


def meta(ds):
    if ds not in _meta:
        _meta[ds] = json.loads(_get(_CFG["bucket"] + ds + "/ept.json", cache=True))
    return _meta[ds]


def _hier(ds, key):
    return json.loads(_get(_CFG["bucket"] + ds + f"/ept-hierarchy/{key}.json", cache=True))


def nodes(ds, bbox3857, maxdepth=99):
    m = meta(ds); b = m["bounds"]; out = []

    def walk(h, key):
        d, x, y, z = map(int, key.split("-"))
        if key not in h or d > maxdepth:
            return
        s = (b[3] - b[0]) / 2 ** d
        x0, y0 = b[0] + x * s, b[1] + y * s
        if x0 + s < bbox3857[0] or x0 > bbox3857[2] or y0 + s < bbox3857[1] or y0 > bbox3857[3]:
            return
        c = h[key]
        if c == -1:
            h = _hier(ds, key); c = h[key]
        if c > 0:
            out.append(key)
        for dx in (0, 1):
            for dy in (0, 1):
                for dz in (0, 1):
                    walk(h, f"{d+1}-{2*x+dx}-{2*y+dy}-{2*z+dz}")

    walk(_hier(ds, "0-0-0-0"), "0-0-0-0")
    return out


def read_bbox(ds, bbox, epsg, drop_deepest=False, threads=8, share_nodes=2.0):
    """Points inside a UTM bbox (x0,y0,x1,y1) as dict of arrays x,y,z,c (classification), in `epsg`.
    Octree nodes wider than `share_nodes` x the bbox width are cached on disk (0 = never): they overlap many tiles."""
    t = tf(epsg, 3857)
    xs, ys = t.transform([bbox[0], bbox[2], bbox[0], bbox[2]], [bbox[1], bbox[1], bbox[3], bbox[3]])
    bb = (min(xs), min(ys), max(xs), max(ys))
    ks = nodes(ds, bb)
    if drop_deepest and ks:
        md = max(int(k.split("-")[0]) for k in ks)
        ks = [k for k in ks if int(k.split("-")[0]) < md]
    if not ks:
        return {k: np.zeros(0) for k in "xyzc"}

    root = meta(ds)["bounds"]; width = bb[2] - bb[0]

    def rd(k):
        node_w = (root[3] - root[0]) / 2 ** int(k.split("-")[0])
        try:
            raw = _get(_CFG["bucket"] + ds + f"/ept-data/{k}.laz", cache=bool(share_nodes) and node_w >= share_nodes * width)
        except requests.HTTPError as e:   # a few surveys list octree nodes whose data file is missing
            if e.response is not None and e.response.status_code == 404:
                return dict(x=np.zeros(0), y=np.zeros(0), z=np.zeros(0), c=np.zeros(0, np.uint8))
            raise
        f = laspy.read(io.BytesIO(raw))
        x = np.asarray(f.x); y = np.asarray(f.y)
        m = (x >= bb[0]) & (x <= bb[2]) & (y >= bb[1]) & (y <= bb[3])
        return dict(x=x[m], y=y[m], z=np.asarray(f.z)[m], c=np.asarray(f.classification)[m])

    with ThreadPoolExecutor(threads) as ex:
        parts = list(ex.map(rd, ks))
    out = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
    out["x"], out["y"] = tf(3857, epsg).transform(out["x"], out["y"])
    m = (out["x"] >= bbox[0]) & (out["x"] <= bbox[2]) & (out["y"] >= bbox[1]) & (out["y"] <= bbox[3])
    return {k: v[m] for k, v in out.items()}


def source_tiles(ds):
    """Per-file bounds of the original survey tiles (cheap coverage map)."""
    return json.loads(_get(_CFG["bucket"] + ds + "/ept-sources/list.json", cache=True))
