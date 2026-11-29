"""Download and prepare per-county inputs: county boundary, TIGER roads, Microsoft building footprints,
OSM power lines/poles (Overture Maps mirror) and Mapillary utility-pole detections.

Everything is public. Only Mapillary needs a token (read from an environment variable, never stored).
"""
import io
import json
import logging
import os
import re
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import requests
import shapely
from shapely.geometry import box, mapping, shape

from .geo import tf, to_utm, transform, utm_epsg

log = logging.getLogger("plmap")
ROAD_CLASSES = {"S1100", "S1200", "S1400", "S1500", "S1640", "S1730", "S1740"}   # TIGER MTFCC kept for road-side scoring


# ---------- counties ----------
def counties(cfg):
    fn = cfg.path("inputs", "counties.geojson")
    if not os.path.exists(fn):
        url = ("https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/1/query"
               f"?where=STATE%3D%27{cfg.state_fips}%27&outFields=GEOID,NAME,BASENAME&f=geojson&outSR=4326")
        r = requests.get(url, timeout=300); r.raise_for_status()
        open(fn, "w").write(r.text)
    feats = json.load(open(fn))["features"]
    out = {}
    for f in feats:
        p = f["properties"]
        key = re.sub(r"[^a-z0-9]+", "_", p["BASENAME"].lower()).strip("_")
        g = shape(f["geometry"])
        c = g.centroid
        out[key] = dict(key=key, geoid=p["GEOID"], name=p["NAME"], geom=g, epsg=utm_epsg(c.x, c.y))
    return out


def selected_counties(cfg):
    allc = counties(cfg)
    if cfg.counties == "all":
        return list(allc.values())
    sel = []
    for c in cfg.counties:
        c = str(c)
        hit = [v for v in allc.values() if v["geoid"] == c or v["key"] == re.sub(r"[^a-z0-9]+", "_", c.lower()).strip("_")]
        if not hit:
            raise ValueError(f"county {c} not found in state {cfg.state}")
        sel.append(hit[0])
    return sel


def county_area(cfg, cty):
    """County polygon in its UTM CRS, optionally clipped to limit_bbox_wgs84 (test runs)."""
    g = cty["geom"]
    if cfg.limit_bbox_wgs84:
        g = g.intersection(box(*cfg.limit_bbox_wgs84))
    return transform(to_utm(cty["epsg"]), g)


# ---------- roads ----------
def roads(cfg, cty):
    import shapefile
    fn = cfg.path("inputs", "roads", f"tl_2024_{cty['geoid']}_roads.zip")
    if not os.path.exists(fn):
        r = requests.get(f"https://www2.census.gov/geo/tiger/TIGER2024/ROADS/tl_2024_{cty['geoid']}_roads.zip", timeout=600)
        r.raise_for_status(); open(fn, "wb").write(r.content)
    z = zipfile.ZipFile(fn); b = f"tl_2024_{cty['geoid']}_roads"
    rd = shapefile.Reader(shp=io.BytesIO(z.read(b + ".shp")), dbf=io.BytesIO(z.read(b + ".dbf")))
    T = tf(4269, cty["epsg"]).transform
    out = []
    for sr in rd.iterShapeRecords():
        if sr.record["MTFCC"] not in ROAD_CLASSES:
            continue
        pts = sr.shape.points; parts = list(sr.shape.parts) + [len(pts)]
        for i in range(len(parts) - 1):
            seg = pts[parts[i]:parts[i + 1]]
            if len(seg) >= 2:
                out.append(dict(geom=transform(T, shapely.LineString(seg)), mtfcc=sr.record["MTFCC"], name=sr.record["FULLNAME"]))
    return out


def road_pieces(road_list, L=100):
    """Cut roads into ~100 m pieces; each piece is scored on both sides."""
    from shapely.ops import substring
    out = []
    for r in road_list:
        g = r["geom"]; n = max(int(round(g.length / L)), 1); step = g.length / n
        for i in range(n):
            s = substring(g, i * step, (i + 1) * step)
            if s.length >= 40:
                out.append(dict(geom=s, mtfcc=r["mtfcc"], name=r["name"]))
    return out


# ---------- buildings ----------
_ms = {}


def _ms_fs(cfg):
    if "fs" not in _ms:
        import adlfs
        import planetary_computer as pc
        import pystac_client
        cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1", modifier=pc.sign_inplace)
        a = cat.get_collection("ms-buildings").assets["delta"]
        fs = adlfs.AzureBlobFileSystem(**a.extra_fields["table:storage_options"])
        root = f"footprints/delta/{cfg.buildings['release']}/ml-buildings.parquet/RegionName=UnitedStates/"
        _ms.update(fs=fs, root=root, qks=[p.split("quadkey=")[1] for p in fs.ls(root)])
    return _ms


def buildings(cfg, cty):
    """Per-county building footprints (UTM): parquet with x, y, area, wkb."""
    fn = cfg.cdir(cty["key"], "inputs", "buildings.parquet")
    if os.path.exists(fn):
        return pd.read_parquet(fn)
    import mercantile
    import pyarrow as pa
    import pyarrow.parquet as pq
    ms = _ms_fs(cfg); poly = cty["geom"]
    if cfg.limit_bbox_wgs84:
        poly = poly.intersection(box(*cfg.limit_bbox_wgs84))
    T = to_utm(cty["epsg"]); rows = []
    for q in ms["qks"]:
        if not box(*mercantile.bounds(mercantile.quadkey_to_tile(q.zfill(9)))).intersects(poly):
            continue
        tb = pa.concat_tables([pq.read_table(ms["fs"].open(f)) for f in ms["fs"].ls(ms["root"] + "quadkey=" + q)])
        w = shapely.from_wkb(tb.column(0).to_numpy(zero_copy_only=False))
        c = shapely.centroid(w); m = shapely.contains_xy(poly, shapely.get_x(c), shapely.get_y(c))
        if not m.any():
            continue
        wu = shapely.transform(w[m], lambda xy: np.column_stack(T(xy[:, 0], xy[:, 1])))
        cu = shapely.centroid(wu)
        rows.append(pd.DataFrame({"x": shapely.get_x(cu), "y": shapely.get_y(cu), "area": shapely.area(wu), "wkb": shapely.to_wkb(wu)}))
        log.info("buildings %s quadkey %s: %d", cty["key"], q, m.sum())
    df = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=["x", "y", "area", "wkb"])
    df.to_parquet(fn)
    return df


# ---------- OSM power via Overture ----------
def _s3_list(base, prefix):
    keys, token = [], None
    while True:
        params = {"list-type": "2", "prefix": prefix}
        if token:
            params["continuation-token"] = token
        r = requests.get(base, params=params, timeout=120); r.raise_for_status()
        keys += re.findall(r"<Key>([^<]+)</Key>", r.text)
        m = re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", r.text)
        if not m:
            return keys
        token = m.group(1)


def osm_power_state(cfg):
    """All Overture `base/infrastructure` features with subtype 'power' in the state's bounding box (WGS84)."""
    fn = cfg.path("inputs", "osm_power_state.parquet")
    if os.path.exists(fn):
        return pd.read_parquet(fn)
    import duckdb
    allc = counties(cfg)
    x0, y0, x1, y1 = shapely.union_all([c["geom"] for c in allc.values()]).bounds
    base = cfg.overture["bucket_url"]
    keys = [k for k in _s3_list(base, f"release/{cfg.overture['release']}/theme=base/type=infrastructure/") if k.endswith(".parquet")]
    if not keys:
        raise RuntimeError(f"no Overture files for release {cfg.overture['release']}; set overture.release to a current one")
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs;")
    # corporate proxies: DuckDB does not read HTTPS_PROXY / SSL_CERT_FILE by itself
    px = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if px:
        from urllib.parse import urlparse
        u = urlparse(px)
        con.execute(f"SET http_proxy='{u.hostname}:{u.port}'")
        if u.username:
            con.execute(f"SET http_proxy_username='{u.username}'"); con.execute(f"SET http_proxy_password='{u.password}'")
    ca = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
    if ca:
        con.execute(f"SET ca_cert_file='{ca}'")
    urls = ",".join(f"'{base}{k}'" for k in keys)
    q = f"""SELECT id, class, subtype, names.primary AS name, geometry AS wkb
            FROM read_parquet([{urls}])
            WHERE subtype='power' AND bbox.xmax>={x0} AND bbox.xmin<={x1} AND bbox.ymax>={y0} AND bbox.ymin<={y1}"""
    df = con.execute(q).df()
    df["wkb"] = df["wkb"].apply(lambda v: bytes(v) if v is not None else None)
    df.to_parquet(fn)
    log.info("overture power features in %s bbox: %d", cfg.state, len(df))
    return df


def osm_county(cfg, cty):
    """OSM lines (GeoJSON, WGS84, with line_id/osm_power) and poles (UTM parquet) clipped to the county."""
    fl = cfg.cdir(cty["key"], "inputs", "osm_lines.geojson"); fp = cfg.cdir(cty["key"], "inputs", "osm_poles.parquet")
    if os.path.exists(fl) and os.path.exists(fp):
        return json.load(open(fl))["features"], pd.read_parquet(fp)
    osm = osm_power_state(cfg); poly = cty["geom"]
    if cfg.limit_bbox_wgs84:
        poly = poly.intersection(box(*cfg.limit_bbox_wgs84))
    kind = {"power_line": "line", "minor_line": "minor_line", "cable": "cable"}
    L = osm[osm["class"].isin(list(kind))]; feats = []
    for (_, r), g in zip(L.iterrows(), shapely.from_wkb(L.wkb.values)):
        if g is None or not g.intersects(poly):
            continue
        gi = g.intersection(poly)
        if gi.is_empty:
            continue
        feats.append({"type": "Feature", "geometry": mapping(gi), "properties": {
            "line_id": f"{cty['key'][:6].upper()}-OSM-{len(feats):05d}", "county": cty["key"],
            "source": f"OpenStreetMap (via Overture {cfg.overture['release']})", "osm_power": kind[r["class"]],
            "overture_id": r["id"], "name": r["name"]}})
    json.dump({"type": "FeatureCollection", "features": feats}, open(fl, "w"))
    P = osm[osm["class"].isin(["power_pole", "power_tower"])]
    pg = shapely.from_wkb(P.wkb.values)
    k = shapely.contains_xy(poly, shapely.get_x(pg), shapely.get_y(pg)) if len(P) else np.zeros(0, bool)
    x, y = to_utm(cty["epsg"])(shapely.get_x(pg)[k], shapely.get_y(pg)[k]) if k.any() else (np.zeros(0), np.zeros(0))
    poles = pd.DataFrame({"x": x, "y": y, "cls": P["class"].values[k] if len(P) else []})
    poles.to_parquet(fp)
    return feats, poles


# ---------- Mapillary ----------
def mapillary_poles(cfg, cty, cell=0.02):
    """Mapillary 'object--support--utility-pole' map features for the county (UTM parquet x, y)."""
    fn = cfg.cdir(cty["key"], "inputs", "mapillary_poles.parquet")
    if os.path.exists(fn):
        return pd.read_parquet(fn)
    tok = os.environ.get(cfg.mapillary["token_env"]) if cfg.mapillary["enabled"] else None
    if not tok:
        log.warning("Mapillary disabled or %s not set: pole evidence will be OSM only", cfg.mapillary["token_env"])
        return pd.DataFrame({"x": [], "y": []})
    H = {"Authorization": "OAuth " + tok}
    poly = cty["geom"] if not cfg.limit_bbox_wgs84 else cty["geom"].intersection(box(*cfg.limit_bbox_wgs84))
    x0, y0, x1, y1 = poly.bounds
    cells = [(i, j) for i in range(int(np.floor(x0 / cell)), int(np.floor(x1 / cell)) + 1)
             for j in range(int(np.floor(y0 / cell)), int(np.floor(y1 / cell)) + 1)
             if box(i * cell, j * cell, (i + 1) * cell, (j + 1) * cell).intersects(poly)]

    def get(bb, depth=0):
        for k in range(4):
            try:
                r = requests.get("https://graph.mapillary.com/map_features", headers=H, timeout=(15, 60), params={
                    "fields": "id,geometry", "bbox": ",".join(f"{v:.5f}" for v in bb),
                    "object_values": "object--support--utility-pole", "limit": 2000})
                if r.status_code == 200:
                    break
            except Exception as e:     # network error: retry with back-off
                log.debug("Mapillary request failed (try %d): %r", k + 1, e)
            time.sleep(3 * (k + 1))
        else:
            return []
        d = r.json().get("data", [])
        if len(d) >= 2000 and depth < 4:      # API caps a response at 2000: split the cell
            mx, my = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
            out = []
            for q in [(bb[0], bb[1], mx, my), (mx, bb[1], bb[2], my), (bb[0], my, mx, bb[3]), (mx, my, bb[2], bb[3])]:
                out += get(q, depth + 1)
            return out
        return d

    # a stalled connection behind some proxies can outlive the per-request timeout, so cap the whole step
    from concurrent.futures import wait
    ex = ThreadPoolExecutor(6)
    futs = [ex.submit(get, (c[0] * cell, c[1] * cell, (c[0] + 1) * cell, (c[1] + 1) * cell)) for c in cells]
    done_, notdone = wait(futs, timeout=max(600, 3 * len(cells)))
    res = [f.result() for f in done_ if f.exception() is None]
    if notdone:
        log.warning("mapillary %s: %d of %d cells timed out; continuing without them", cty["key"], len(notdone), len(cells))
    ex.shutdown(wait=False, cancel_futures=True)
    pts = {d["id"]: d["geometry"]["coordinates"] for r in res for d in r if "geometry" in d}
    lon = np.array([v[0] for v in pts.values()]); lat = np.array([v[1] for v in pts.values()])
    x, y = to_utm(cty["epsg"])(lon, lat) if len(lon) else (np.zeros(0), np.zeros(0))
    df = pd.DataFrame({"x": x, "y": y}); df.to_parquet(fn)
    log.info("mapillary poles %s: %d", cty["key"], len(df))
    return df


def extra_lines(cfg, cty):
    """Optional third-party line files (e.g. vendor or satellite lines) clipped to the county, in UTM."""
    out = []
    poly = cty["geom"]
    for e in cfg.extra_lines or []:
        for f in json.load(open(e["path"]))["features"]:
            g = shape(f["geometry"])
            if g.intersects(poly):
                out.append((dict(f["properties"], source=e.get("source", "extra")), transform(to_utm(cty["epsg"]), g.intersection(poly))))
    return out
