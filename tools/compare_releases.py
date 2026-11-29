"""Compare two releases (zip files or unpacked folders) feature by feature and file by file.

    python tools/compare_releases.py OLD NEW [--county KEY ...] [--tol 1e-6] [--json report.json]

Use it whenever code changes should not change the output (a refactor, a dependency upgrade) or to see exactly what a
change did. Features are matched on `line_id`. Reported:
- features only in OLD / only in NEW, per county;
- matched features whose geometry differs (beyond `--tol` degrees, about 0.1 m at 1e-6) and by how much (metres);
- matched features whose properties differ, counted per property;
- for the CSV files: rows and columns that differ (numbers compared with a relative tolerance of 1e-9).
Exit status 0 when nothing differs, 1 otherwise.
"""
import argparse
import collections
import io
import json
import os
import sys
import zipfile

import pandas as pd
import shapely
from shapely.geometry import shape

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from plmap.geo import tf, transform  # noqa: E402


class Release:
    """Read files from a release zip or folder by name."""

    def __init__(self, path):
        self.path = path
        self.zip = zipfile.ZipFile(path) if path.endswith(".zip") else None

    def names(self):
        return set(self.zip.namelist()) if self.zip else set(os.listdir(self.path))

    def open(self, name):
        if self.zip:
            return io.BytesIO(self.zip.read(name))
        return open(os.path.join(self.path, name), "rb")

    def geojson(self):
        name = next(n for n in self.names() if n.endswith("_power_lines.geojson"))
        with self.open(name) as f:
            return json.load(f)["features"]


def compare_features(A, B, counties=None, tol=1e-6):
    if counties:
        A = [f for f in A if f["properties"].get("county") in counties]
        B = [f for f in B if f["properties"].get("county") in counties]
    a = {f["properties"]["line_id"]: f for f in A}
    b = {f["properties"]["line_id"]: f for f in B}
    only_a = collections.Counter(a[k]["properties"].get("county") for k in a.keys() - b.keys())
    only_b = collections.Counter(b[k]["properties"].get("county") for k in b.keys() - a.keys())
    T = tf(4326, 5070).transform
    geom_diff = []; prop_diff = collections.Counter(); examples = {}
    for k in sorted(a.keys() & b.keys()):
        ga, gb = shape(a[k]["geometry"]), shape(b[k]["geometry"])
        if not ga.equals_exact(gb, tol):
            geom_diff.append((k, round(shapely.hausdorff_distance(transform(T, ga), transform(T, gb)), 2)))
        pa, pb = a[k]["properties"], b[k]["properties"]
        for p in pa.keys() | pb.keys():
            if pa.get(p) != pb.get(p):
                prop_diff[p] += 1; examples.setdefault(p, (k, pa.get(p), pb.get(p)))
    return dict(n_old=len(a), n_new=len(b), only_old=dict(only_a), only_new=dict(only_b),
                geometry_differs=len(geom_diff), geometry_max_m=max((d for _, d in geom_diff), default=0.0),
                geometry_examples=sorted(geom_diff, key=lambda x: -x[1])[:10],
                properties_differ=dict(prop_diff), property_examples=examples)


def compare_csv(ra, rb, name, key="county"):
    with ra.open(name) as f:
        A = pd.read_csv(f)
    with rb.open(name) as f:
        B = pd.read_csv(f)
    out = dict(rows_old=len(A), rows_new=len(B), cols_only_old=sorted(set(A) - set(B)), cols_only_new=sorted(set(B) - set(A)))
    if key in A and key in B:
        A, B = A.set_index(key), B.set_index(key)
        common = A.index.intersection(B.index); cols = [c for c in A.columns if c in B.columns]
        diff = collections.Counter()
        for c in cols:
            x, y = A.loc[common, c], B.loc[common, c]
            if pd.api.types.is_numeric_dtype(x) and pd.api.types.is_numeric_dtype(y):
                bad = ~((x - y).abs() <= 1e-9 * (x.abs() + 1) ) & ~(x.isna() & y.isna())
            else:
                bad = (x.astype(str) != y.astype(str)) & ~(x.isna() & y.isna())
            if bad.any():
                diff[c] = int(bad.sum())
        out.update(rows_only_old=sorted(map(str, A.index.difference(B.index))), rows_only_new=sorted(map(str, B.index.difference(A.index))),
                   columns_differ=dict(diff))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("old"); ap.add_argument("new")
    ap.add_argument("--county", nargs="*", default=None)
    ap.add_argument("--tol", type=float, default=1e-6)
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    ra, rb = Release(a.old), Release(a.new)
    rep = dict(features=compare_features(ra.geojson(), rb.geojson(), set(a.county) if a.county else None, a.tol))
    rep["files_only_old"] = sorted(ra.names() - rb.names()); rep["files_only_new"] = sorted(rb.names() - ra.names())
    for n in sorted(ra.names() & rb.names()):
        if n.endswith(("summary_by_county.csv", "county_checks.csv")):
            rep[n] = compare_csv(ra, rb, n)
        elif n.endswith("km_by_utility.csv"):
            rep[n] = compare_csv(ra, rb, n, key="utility")
    txt = json.dumps(rep, indent=1, default=str)
    print(txt)
    if a.json:
        with open(a.json, "w") as f:
            f.write(txt)
    F = rep["features"]
    same = not (F["only_old"] or F["only_new"] or F["geometry_differs"] or F["properties_differ"])
    sys.exit(0 if same else 1)


if __name__ == "__main__":
    main()
