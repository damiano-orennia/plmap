"""Command line: python -m plmap <command> -c config.yaml [--county NAME]

  counties  print the county keys selected by the config (for scripting parallel runs)
  inputs    download county boundary, roads, buildings, OSM power, Mapillary poles
  plan      choose lidar survey per tile and the tiles to process
  run       process planned tiles (the long step; resumable)
  lines     finalize + dedupe county lines
  gapfill   continuity gap fill
  frontier  (populated mode) follow lines off the processed area, re-run until converged
  package   one lines-only GeoJSON + CSVs for the whole state
  qa        render a random check grid over NAIP (--what lines|fills)
  view      draw the packaged lines over NAIP for an area: --bbox LON0 LAT0 LON1 LAT1 [--out FILE.jpg]
  all       everything above in order, county by county, then package
"""
import argparse
import logging
import os
import sys
import time

from . import config, ept, frontier, gapfill, inputs, lines, package, plan, qa, tiles

log = logging.getLogger("plmap")


def county_all(cfg, c, workers=None):
    t0 = time.time()
    inputs.roads(cfg, c); inputs.buildings(cfg, c); inputs.osm_county(cfg, c)
    if cfg.gapfill["enabled"]:
        inputs.mapillary_poles(cfg, c)
    p = plan.build_plan(cfg, c)
    tiles.run(cfg, c, p, workers)
    lines.finalize(cfg, c); lines.dedupe(cfg, c)
    if cfg.frontier["enabled"] and cfg.tile_selection == "populated":
        extra = set()
        for _round in range(cfg.frontier["max_rounds"]):
            new = frontier.frontier_tiles(cfg, c)
            if len(new) < cfg.frontier["min_new_tiles"]:
                break
            extra |= new; p = plan.build_plan(cfg, c, extra_tiles=extra)
            tiles.run(cfg, c, p, workers); lines.finalize(cfg, c); lines.dedupe(cfg, c)
    if cfg.gapfill["enabled"]:
        gapfill.run(cfg, c)
    log.info("%s done in %.1f h", c["key"], (time.time() - t0) / 3600)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="plmap", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["counties", "inputs", "plan", "run", "lines", "gapfill", "frontier", "package", "qa", "view", "all"])
    ap.add_argument("-c", "--config", required=True)
    ap.add_argument("--county", action="append", help="limit to these counties (repeatable)")
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--what", default="lines", choices=["lines", "fills"])
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--kind", default=None, help="qa lines: only this lidar_kind (road_side, road_side_poles, off_road)")
    ap.add_argument("--bbox", type=float, nargs=4, metavar=("LON0", "LAT0", "LON1", "LAT1"), help="view: area to draw")
    ap.add_argument("--out", default=None, help="view: output image path")
    a = ap.parse_args(argv)
    cfg = config.load(a.config)
    os.makedirs(cfg.root, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(cfg.path("logs", "plmap.log"))])
    for noisy in ("azure", "urllib3", "rasterio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    if a.county:
        cfg["counties"] = a.county
    ept.setup(cfg.lidar["bucket_url"], cfg.path("cache", "ept"))
    ctys = inputs.selected_counties(cfg)
    if a.command == "counties":
        print(" ".join(c["key"] for c in ctys)); return
    if a.command == "package":
        package.package(cfg, ctys); return
    if a.command == "view":
        if not a.bbox:
            ap.error("view needs --bbox LON0 LAT0 LON1 LAT1")
        qa.area(cfg, a.bbox, out=a.out); return
    for c in ctys:
        if a.command == "inputs":
            inputs.roads(cfg, c); inputs.buildings(cfg, c); inputs.osm_county(cfg, c); inputs.mapillary_poles(cfg, c)
        elif a.command == "plan":
            plan.build_plan(cfg, c)
        elif a.command == "run":
            import json
            tiles.run(cfg, c, json.load(open(cfg.cdir(c["key"], "plan.json"))), a.workers)
        elif a.command == "lines":
            lines.finalize(cfg, c); lines.dedupe(cfg, c)
        elif a.command == "gapfill":
            gapfill.run(cfg, c)
        elif a.command == "frontier":
            new = frontier.frontier_tiles(cfg, c)
            if new:
                plan.build_plan(cfg, c, extra_tiles=new)
        elif a.command == "qa":
            qa.grid(cfg, c, a.what, seed=a.seed, kind=a.kind)
        elif a.command == "all":
            county_all(cfg, c, a.workers)
    if a.command == "all":
        package.package(cfg, ctys)


if __name__ == "__main__":
    main()
