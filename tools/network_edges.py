"""Rebuild network edge geometry from the delivered files (the edge CSV stores positions, not geometry, to stay small).

usage:
  python tools/network_edges.py PA_power_lines.geojson PA_network_edges.csv out_edges.geojson [--county lawrence]

Each edge is the stretch of its line (line_id, part) between start_m and end_m, measured in EPSG:5070 metres.
Output: GeoJSON of MultiLineString edges (WGS84) with edge_id, line_id, from_node, to_node, length_m, network_id.
"""
import argparse
import csv
import json
import os
import sys

import shapely
import shapely.ops
from shapely.geometry import MultiLineString, mapping, shape

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from plmap.geo import tf, transform  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lines"); ap.add_argument("edges"); ap.add_argument("out"); ap.add_argument("--county")
    a = ap.parse_args()
    T = tf(4326, 5070).transform; B = tf(5070, 4326).transform
    G = {f["properties"]["line_id"]: f for f in json.load(open(a.lines))["features"]
         if not a.county or f["properties"].get("county") == a.county}
    cache, out = {}, []
    for r in csv.DictReader(open(a.edges)):
        f = G.get(r["line_id"])
        if f is None:
            continue
        if r["line_id"] not in cache:
            cache[r["line_id"]] = transform(T, shape(f["geometry"]))
        part = cache[r["line_id"]].geoms[int(r["part"])]
        seg = shapely.ops.substring(part, float(r["start_m"]), float(r["end_m"]))
        out.append({"type": "Feature", "geometry": mapping(shapely.set_precision(transform(B, MultiLineString([seg.coords])), 1e-7)),
                    "properties": {k: r[k] for k in ("edge_id", "line_id", "from_node", "to_node", "length_m", "network_id")}})
    json.dump({"type": "FeatureCollection", "features": out}, open(a.out, "w"))
    print(f"{len(out):,} edges -> {a.out}")


if __name__ == "__main__":
    main()
