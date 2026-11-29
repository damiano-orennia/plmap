"""LEGACY: apply plmap's final alignment step to the Nevada v5 file, which was built with the Nov 2026 pilot
scripts (before plmap existed). This is how Nevada v6-v10 were produced. New states should run plmap end to end.

usage:
  python tools/legacy/nv_apply_alignment.py IN.geojson OUT.geojson --roads-dir DIR --counties nv_counties.geojson \
      [--poles poles_lonlat.npy] [--epsg 32611]

  IN        Nevada v5 main file: features with source 'Lidar ...', 'Gap fill', 'Satellite Analysis ...', 'OpenStreetMap',
            'Both'; properties county / county_geoid
  --roads-dir  folder with TIGER tl_<year>_<geoid>_roads.zip files for the counties in IN
  --poles   optional N x 2 array of utility poles (lon, lat), e.g. Mapillary detections, used as gap evidence

Satellite Analysis lines are treated like gap fills (aligned, bridged, combined). OSM / 'Both' lines are anchors.
Writes OUT (distribution lines only) and OUT.stats.json.
"""
import argparse
import collections
import glob
import io
import json
import logging
import os
import sys
import zipfile

import numpy as np
import shapefile
import shapely
from shapely.geometry import MultiLineString, mapping, shape

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from plmap import align, package  # noqa: E402
from plmap.geo import tf, transform  # noqa: E402
from plmap.inputs import ROAD_CLASSES  # noqa: E402


def roads(roads_dir, geoid, epsg):
    z_fn = glob.glob(os.path.join(roads_dir, f"tl_*_{geoid}_roads.zip"))[0]
    b = os.path.basename(z_fn)[:-4]; z = zipfile.ZipFile(z_fn)
    rd = shapefile.Reader(shp=io.BytesIO(z.read(b + ".shp")), dbf=io.BytesIO(z.read(b + ".dbf")))
    R = []; t = tf(4269, epsg).transform
    for sr in rd.iterShapeRecords():
        if sr.record["MTFCC"] not in ROAD_CLASSES:
            continue
        pts = sr.shape.points; parts = list(sr.shape.parts) + [len(pts)]
        for i in range(len(parts) - 1):
            seg = pts[parts[i]:parts[i + 1]]
            if len(seg) >= 2:
                R.append(dict(geom=transform(t, shapely.LineString(seg)), mtfcc=sr.record["MTFCC"], name=sr.record["FULLNAME"]))
    return R


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src"); ap.add_argument("out")
    ap.add_argument("--roads-dir", required=True); ap.add_argument("--counties", required=True)
    ap.add_argument("--poles", default=None); ap.add_argument("--epsg", type=int, default=32611)
    a = ap.parse_args()
    log = logging.getLogger("plmap")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    EP = a.epsg; T = tf(4326, EP).transform; B = tf(EP, 4326).transform
    D = json.load(open(a.src)); F = D["features"]
    POLES = None
    if a.poles:
        ll = np.load(a.poles); px, py = tf(4326, EP).transform(ll[:, 0], ll[:, 1]); POLES = np.column_stack([px, py])
    GID = {f["properties"]["county"]: f["properties"]["county_geoid"] for f in F if f["properties"].get("county_geoid")}
    by = collections.defaultdict(list)
    for f in F:
        by[f["properties"].get("county_geoid") or GID[f["properties"]["county"]]].append(f)
    new, stats = [], {}
    for geoid, fs in by.items():
        items = []
        for f in fs:
            p = dict(f["properties"]); s = str(p.get("source"))
            role = "lidar" if s.startswith("Lidar") else ("fill" if (s == "Gap fill" or s.startswith("Satellite")) else "osm")
            if role == "lidar" and not p.get("lidar_kind"):
                p["lidar_kind"] = "road_side"
            p["gap_fill"] = 1 if role == "fill" else 0
            g = transform(T, shape(f["geometry"]))
            if g.geom_type == "MultiLineString" and len(g.geoms) == 1:
                g = g.geoms[0]
            items.append(dict(role=role, standard=True, anchor=s in ("OpenStreetMap", "Both"), geom=g, props=p))
        res, st = align.align(items, roads(a.roads_dir, geoid, EP), poles=POLES)
        n = 0; cn = fs[0]["properties"]["county"]
        for it in res:
            p = it["props"]; g = it["geom"]
            if p.get("merged_parts"):
                p["line_id"] = f"NV-{geoid}-LN-{n:05d}"; n += 1
            if it["role"] != "osm":
                p["length_m"] = round(g.length, 1)
            p["confidence"] = "standard"
            parts = [q for q in getattr(g, "geoms", [g]) if q.geom_type == "LineString" and q.length > 0]
            if parts:
                m = transform(B, MultiLineString([list(q.coords) for q in parts]))
                new.append({"type": "Feature", "properties": p, "geometry": mapping(shapely.set_precision(m, 1e-7))})
        stats[cn] = {k: (round(v, 1) if isinstance(v, float) else v) for k, v in st.items()}
        log.info("%s %s", cn, stats[cn])
    ctys = [dict(geom=shape(f["geometry"])) for f in json.load(open(a.counties))["features"]]
    new, stats["_cross_county_joins"] = package.join_across_counties(new, ctys)
    other = [f for f in new if not package.is_distribution(f["properties"])]
    new = [f for f in new if package.is_distribution(f["properties"])]
    stats["_non_distribution_lines_left_out"] = len(other)
    assert {f["geometry"]["type"] for f in new} == {"MultiLineString"}
    D["features"] = new
    json.dump(D, open(a.out, "w")); json.dump(stats, open(a.out + ".stats.json", "w"), indent=1)
    print(len(F), "->", len(new))


if __name__ == "__main__":
    main()
