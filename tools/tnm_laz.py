"""List and download LAZ tiles of a 3DEP survey that is only on the USGS TNM download site (not in the EPT bucket),
such as PA_17County_D24 (the 2024-25 leaf-off survey of 17 Pennsylvania counties).

usage:
  python tools/tnm_laz.py list -c config/PA.yaml --county york --project PA_17County_D24 --out york_d24.csv
  python tools/tnm_laz.py download york_d24.csv /data/laz/PA_17County_D24      # run where rockyweb can be reached

`list` asks the TNM products API (dataset "Lidar Point Cloud (LPC)") for tiles intersecting the county and keeps the
ones whose title contains --project. `download` fetches them (skips finished files, writes .part then renames).
Then add the folder to the config as a local LAZ source, re-plan and re-run the county:

  lidar:
    local_laz:
      - {name: PA_17County_D24, local_dir: /data/laz/PA_17County_D24, prefer: true}   # ahead of older EPT surveys

The download site (rockyweb.usgs.gov) may ask scripted clients to pass a browser check; if `download` is refused,
download the URLs in the CSV with a browser download manager into the same folder. Size: PA_17County_D24 over the
15 processed counties is about 22,400 tiles / 2.9 TB (TNM API, Nov 2026).
"""
import argparse
import csv
import os
import sys
import time

import requests

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
API = "https://tnmaccess.nationalmap.gov/api/v1/products"


def list_tiles(bbox, project):
    out, off = [], 0
    while True:
        r = requests.get(API, params={"datasets": "Lidar Point Cloud (LPC)", "bbox": ",".join(map(str, bbox)), "max": 1000,
                                      "offset": off, "outputFormat": "JSON"}, timeout=300)
        r.raise_for_status(); d = r.json(); items = d.get("items", [])
        out += [dict(title=i["title"], url=i["downloadURL"], bytes=i.get("sizeInBytes") or 0,
                     bbox=",".join(str(i["boundingBox"][k]) for k in ("minX", "minY", "maxX", "maxY")))
                for i in items if project in i["title"]]
        off += len(items)
        if not items or off >= d.get("total", 0):
            break
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    lp = sp.add_parser("list"); lp.add_argument("-c", "--config", required=True); lp.add_argument("--county", nargs="+", required=True)
    lp.add_argument("--project", required=True); lp.add_argument("--out", required=True)
    d = sp.add_parser("download"); d.add_argument("csv"); d.add_argument("folder"); d.add_argument("--pause", type=float, default=1.0)
    a = ap.parse_args()
    if a.cmd == "list":
        import shapely

        from plmap import config, inputs
        cfg = config.load(a.config); cfg["counties"] = a.county
        rows = {}
        for c in inputs.selected_counties(cfg):
            for t in list_tiles(c["geom"].bounds, a.project):
                x0, y0, x1, y1 = map(float, t["bbox"].split(","))
                if shapely.box(x0, y0, x1, y1).intersects(c["geom"]):
                    rows[t["url"]] = dict(t, county=c["key"])
        with open(a.out, "w", newline="") as fh:
            w = csv.DictWriter(fh, ["county", "title", "url", "bytes", "bbox"]); w.writeheader(); w.writerows(rows.values())
        print(f"{len(rows):,} tiles, {sum(r['bytes'] for r in rows.values()) / 1e9:,.0f} GB -> {a.out}")
    else:
        os.makedirs(a.folder, exist_ok=True)
        for r in csv.DictReader(open(a.csv)):
            fn = os.path.join(a.folder, r["url"].rsplit("/", 1)[-1])
            if os.path.exists(fn) and os.path.getsize(fn) == int(r["bytes"] or 0):
                continue
            with requests.get(r["url"], stream=True, timeout=600) as resp:
                resp.raise_for_status()
                with open(fn + ".part", "wb") as fh:
                    for chunk in resp.iter_content(1 << 20):
                        fh.write(chunk)
            os.replace(fn + ".part", fn); time.sleep(a.pause)


if __name__ == "__main__":
    main()
