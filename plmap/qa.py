"""Visual QA: a 4x3 grid of random new lines (or gap fills) drawn over NAIP imagery with the wire returns.
A reviewer marks each panel genuine / not genuine. Our acceptance bar was >= 11 of 12 genuine per county."""
import logging
import os
import pickle

import numpy as np
import planetary_computer as pc
import pystac_client
import rasterio
from affine import Affine
from PIL import Image, ImageDraw
from rasterio.enums import Resampling
from rasterio.windows import from_bounds
from scipy.ndimage import map_coordinates

from .geo import tf

log = logging.getLogger("plmap")
_cat = None


def naip(bb, epsg, year=None, res=0.6):
    global _cat
    if _cat is None:
        _cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1", modifier=pc.sign_inplace)
    t = tf(epsg, 4326); x0, y0 = t.transform(bb[0], bb[1]); x1, y1 = t.transform(bb[2], bb[3])
    items = list(_cat.search(collections=["naip"], bbox=[x0, y0, x1, y1]).items())
    if year:
        items = [i for i in items if i.datetime.year == year]
    else:
        items.sort(key=lambda i: i.datetime, reverse=True)
    W = int((bb[2] - bb[0]) / res); H = int((bb[3] - bb[1]) / res)
    out = np.zeros((3, H, W), np.float32); filled = np.zeros((H, W), bool)
    gx, gy = np.meshgrid(bb[0] + (np.arange(W) + 0.5) * res, bb[3] - (np.arange(H) + 0.5) * res)
    for it in items[:12]:  # newest first, until the view is filled (border views need tiles from two states)
        with rasterio.open(pc.sign(it.assets["image"].href)) as src:
            sx, sy = tf(epsg, src.crs.to_epsg()).transform(gx, gy)
            win = from_bounds(sx.min() - 5, sy.min() - 5, sx.max() + 5, sy.max() + 5, transform=src.transform).round_offsets().round_lengths()
            # Read at no finer than half the output pixel: newer NAIP is 0.3 m, and a full-resolution boundless
            # read of a whole view (e.g. an Ohio tile over a PA border town) needs several GB.
            k = max(1.0, (res / 2) / abs(src.transform.a))
            h = max(1, int(round(win.height / k))); w = max(1, int(round(win.width / k)))
            arr = src.read([1, 2, 3], window=win, out_shape=(3, h, w), boundless=True, fill_value=0,
                           resampling=Resampling.average).astype(np.float32)
            wt = src.window_transform(win) * Affine.scale(win.width / w, win.height / h)
        c, r = ~wt * (sx, sy)
        for b in range(3):
            v = map_coordinates(arr[b], [r - 0.5, c - 0.5], order=1, mode="constant", cval=0)
            m = (~filled) & (v > 0); out[b][m] = v[m]
        filled |= out[0] > 0
        if filled.all():
            break
    return out


def grid(cfg, cty, what="lines", n=12, seed=0, out=None, kind=None):
    key = cty["key"]; ep = cty["epsg"]
    if what == "lines":
        K = pickle.load(open(cfg.cdir(key, "lines_final.pkl"), "rb")); K = K[K.tier == "high"]
        if kind:
            K = K[K.kind == kind]
        geoms = list(K.final_geom)
        labels = [f"{r.kind} cov {r.cover:.2f} con {r.contrast:.0f} h {r.hag or 0:.1f}" for r in K.itertuples()]
    else:
        A = pickle.load(open(cfg.cdir(key, "gapfills.pkl"), "rb")); geoms = list(A.geom); labels = list(A.gap_class)
    if not geoms:
        log.warning("nothing to render"); return None
    rng = np.random.default_rng(seed); pick = rng.choice(len(geoms), min(n, len(geoms)), replace=False)
    td = os.path.dirname(cfg.cdir(key, "tiles", "x")); S = cfg.tile_size_m
    panels = []
    for i in pick:
        g = geoms[i]; c = g.centroid; bb = (c.x - 150, c.y - 150, c.x + 150, c.y + 150)
        im = Image.fromarray(np.moveaxis(naip(bb, ep, cfg.qa["naip_year"]), 0, -1).clip(0, 255).astype(np.uint8)).resize((500, 500))
        dr = ImageDraw.Draw(im); sc = 500 / 300
        for tx in range(int(bb[0] // S), int(bb[2] // S) + 1):
            for ty in range(int(bb[1] // S), int(bb[3] // S) + 1):
                f = os.path.join(td, f"{tx}_{ty}.npz")
                if os.path.exists(f):
                    z = np.load(f); w = z["xyz"][(z["h"] >= 4.5) & (z["lin"] > 0.6)]
                    for x, y in w[:, :2]:
                        if bb[0] <= x <= bb[2] and bb[1] <= y <= bb[3]:
                            px, py = (x - bb[0]) * sc, (bb[3] - y) * sc; dr.ellipse([px - 2, py - 2, px + 2, py + 2], fill=(255, 0, 0))
        for ls in getattr(g, "geoms", [g]):
            dr.line([((x - bb[0]) * sc, (bb[3] - y) * sc) for x, y in ls.coords], fill=(255, 255, 0), width=2)
        dr.rectangle([0, 0, 500, 16], fill=(0, 0, 0)); dr.text((4, 2), f"{key} {labels[i]}", fill=(255, 255, 0))
        panels.append(im)
    W = Image.new("RGB", (2000, 500 * ((len(panels) + 3) // 4)))
    for k, im in enumerate(panels):
        W.paste(im, ((k % 4) * 500, (k // 4) * 500))
    out = out or cfg.path("output", "qa", f"{key}_{what}_{seed}.jpg")
    W.save(out, quality=85)
    log.info("QA grid: %s (yellow = line, red = wire returns)", out)
    return out


# colours for area(): what a reviewer sees on the check image
COLOURS = [("mapped (OSM)", (0, 255, 0)), ("lidar / combined, standard", (255, 255, 0)), ("low_review", (255, 140, 0)),
           ("road bridge", (255, 0, 255)), ("other gap fill", (0, 255, 255)), ("side switch", (255, 255, 255))]


def _colour(p):
    gc = p.get("gap_fill_class"); src = str(p.get("source") or "")
    if src.startswith("OpenStreetMap"):
        return COLOURS[0][1]
    if p.get("confidence") != "standard":
        return COLOURS[2][1]
    if gc == "road_bridge":
        return COLOURS[3][1]
    if gc == "side_switch":
        return COLOURS[5][1]
    if src == "Gap fill":
        return COLOURS[4][1]
    return COLOURS[1][1]


def area(cfg, bbox_wgs84, out=None, res=2.0, geojson=None):
    """Check image for an area: every delivered line inside `bbox_wgs84` (lon0, lat0, lon1, lat1) drawn over the
    latest NAIP. Reads the packaged state GeoJSON (or `geojson`). Colours: see COLOURS (a legend is drawn)."""
    import json

    from shapely.geometry import box, shape

    from .geo import transform, utm_epsg
    lon0, lat0, lon1, lat1 = bbox_wgs84
    ep = utm_epsg((lon0 + lon1) / 2, (lat0 + lat1) / 2); T = tf(4326, ep).transform
    x0, y0 = T(lon0, lat0); x1, y1 = T(lon1, lat1); B = box(x0, y0, x1, y1)
    src = geojson or cfg.path("output", f"{cfg.state}_power_lines.geojson")
    img = np.moveaxis(naip((x0, y0, x1, y1), ep, cfg.qa["naip_year"], res=res), 0, -1)
    im = Image.fromarray((img * 1.15).clip(0, 255).astype(np.uint8)); dr = ImageDraw.Draw(im); sc = 1 / res
    n = 0
    for f in json.load(open(src))["features"]:
        g = shape(f["geometry"]); b = g.bounds
        if b[2] < lon0 or b[0] > lon1 or b[3] < lat0 or b[1] > lat1:
            continue
        g = transform(T, g)
        if not g.intersects(B):
            continue
        n += 1; c = _colour(f["properties"])
        for ls in getattr(g, "geoms", [g]):
            dr.line([((x - x0) * sc, (y1 - y) * sc) for x, y in ls.coords], fill=c, width=3)
    dr.rectangle([0, 0, 260, 18 * len(COLOURS) + 6], fill=(0, 0, 0))
    for k, (lab, c) in enumerate(COLOURS):
        dr.line([(6, 12 + 18 * k), (36, 12 + 18 * k)], fill=c, width=4); dr.text((44, 5 + 18 * k), lab, fill=(255, 255, 255))
    out = out or cfg.path("output", "qa", f"area_{lon0:.3f}_{lat0:.3f}.jpg")
    im.save(out, quality=88)
    log.info("area check image: %s (%d lines)", out, n)
    return out
