"""Second lidar source: USGS 3DEP surveys mirrored as COPC files on Microsoft Planetary Computer
(collection `3dep-lidar-copc`). Some surveys missing from the AWS EPT bucket are here (e.g. Luzerne County
PA 2018). Files are read in pieces over HTTPS (no full download); hrefs are signed at read time.

Config:
  lidar:
    planetary_computer:
      - {match: "PA_LuzerneCounty_2018", year: 2018}   # substring of the STAC item id
"""
import logging
import re

import numpy as np
from pyproj import Transformer

log = logging.getLogger("plmap")
COLLECTION = "3dep-lidar-copc"
_cat = None


def catalog():
    global _cat
    if _cat is None:
        import planetary_computer as pc
        import pystac_client
        _cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1", modifier=pc.sign_inplace)
    return _cat


def items(bbox_wgs84, match):
    """[(item_id, unsigned href, shapely geometry)] for items whose id contains `match`."""
    from shapely.geometry import shape
    out = []
    for it in catalog().search(collections=[COLLECTION], bbox=list(bbox_wgs84), max_items=50000).items():
        if match in it.id:
            href = re.sub(r"\?.*$", "", it.assets["data"].href)
            out.append((it.id, href, shape(it.geometry)))
    return out


def read_bbox(hrefs, bbox, epsg, resolution=1.0):
    """Points inside the UTM bbox (x0,y0,x1,y1) from one or more COPC files, as dict x,y,z,c in `epsg` metres.
    `resolution` (m) stops at the octree level with about that point spacing: 1.0 gives about 7 pts/m2, enough for
    wire detection, and reads about 40% faster than full density on 20+ pts/m2 surveys."""
    import laspy
    import planetary_computer as pc
    from laspy.copc import Bounds
    parts = []
    for h in hrefs:
        with laspy.CopcReader.open(pc.sign(h)) as r:
            crs = r.header.parse_crs()
            hcrs = crs.sub_crs_list[0] if crs.is_compound else crs
            zf = 1.0
            if crs.is_compound and "foot" in crs.sub_crs_list[1].axis_info[0].unit_name.lower():
                zf = 0.3048006096
            to_f = Transformer.from_crs(epsg, hcrs, always_xy=True)
            xs, ys = to_f.transform([bbox[0], bbox[2], bbox[0], bbox[2]], [bbox[1], bbox[1], bbox[3], bbox[3]])
            p = r.query(Bounds(mins=np.array([min(xs), min(ys)]), maxs=np.array([max(xs), max(ys)])), resolution=resolution)
            if len(p) == 0:
                continue
            x, y = Transformer.from_crs(hcrs, epsg, always_xy=True).transform(np.asarray(p.x), np.asarray(p.y))
            parts.append(dict(x=x, y=y, z=np.asarray(p.z) * zf, c=np.asarray(p.classification)))
    if not parts:
        return {k: np.zeros(0) for k in "xyzc"}
    out = {k: np.concatenate([q[k] for q in parts]) for k in "xyzc"}
    m = (out["x"] >= bbox[0]) & (out["x"] <= bbox[2]) & (out["y"] >= bbox[1]) & (out["y"] <= bbox[3])
    return {k: v[m] for k, v in out.items()}


# ---------- third source: a folder of downloaded LAZ/LAS files (e.g. from the USGS TNM download site) ----------
def local_index(folder, cache=None):
    """[(path, shapely bbox in WGS84)] for every .laz/.las file in `folder` (headers only; cached as JSON)."""
    import glob
    import json
    import os

    import laspy
    from shapely.geometry import box
    cache = cache or os.path.join(folder, "_plmap_index.json")
    idx = json.load(open(cache)) if os.path.exists(cache) else {}
    for f in sorted(glob.glob(os.path.join(folder, "*.la[sz]"))):
        k = os.path.basename(f)
        if k in idx:
            continue
        with laspy.open(f) as r:
            crs = r.header.parse_crs()
            hcrs = crs.sub_crs_list[0] if crs.is_compound else crs
            t = Transformer.from_crs(hcrs, 4326, always_xy=True)
            xs, ys = t.transform([r.header.mins[0], r.header.maxs[0]] * 2, [r.header.mins[1]] * 2 + [r.header.maxs[1]] * 2)
            idx[k] = [min(xs), min(ys), max(xs), max(ys)]
    json.dump(idx, open(cache, "w"))
    return [(os.path.join(folder, k), box(*b)) for k, b in idx.items()]


def read_bbox_local(paths, bbox, epsg):
    """Points inside the UTM bbox from local LAZ/LAS files (whole files are decompressed, filtered in chunks)."""
    import laspy
    parts = []
    for f in paths:
        with laspy.open(f) as r:
            crs = r.header.parse_crs()
            hcrs = crs.sub_crs_list[0] if crs.is_compound else crs
            zf = 0.3048006096 if (crs.is_compound and "foot" in crs.sub_crs_list[1].axis_info[0].unit_name.lower()) else 1.0
            to_f = Transformer.from_crs(epsg, hcrs, always_xy=True)
            xs, ys = to_f.transform([bbox[0], bbox[2], bbox[0], bbox[2]], [bbox[1], bbox[1], bbox[3], bbox[3]])
            for ch in r.chunk_iterator(5_000_000):
                x = np.asarray(ch.x); y = np.asarray(ch.y)
                m = (x >= min(xs)) & (x <= max(xs)) & (y >= min(ys)) & (y <= max(ys))
                if m.any():
                    X, Y = Transformer.from_crs(hcrs, epsg, always_xy=True).transform(x[m], y[m])
                    parts.append(dict(x=X, y=Y, z=np.asarray(ch.z)[m] * zf, c=np.asarray(ch.classification)[m]))
    if not parts:
        return {k: np.zeros(0) for k in "xyzc"}
    out = {k: np.concatenate([q[k] for q in parts]) for k in "xyzc"}
    m = (out["x"] >= bbox[0]) & (out["x"] <= bbox[2]) & (out["y"] >= bbox[1]) & (out["y"] <= bbox[3])
    return {k: v[m] for k, v in out.items()}
