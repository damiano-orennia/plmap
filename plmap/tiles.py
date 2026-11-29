"""Process planned tiles: read lidar, detect wire points and Hough lines, write one .npz + .json per tile.

Resumable: a tile with an existing output for the same dataset is skipped; failed tiles are retried on the
next run. Run on as many cores as you have; each tile is independent (about 5-15 s per tile per core).
"""
import json
import logging
import os
import time
from multiprocessing import Pool

import numpy as np

from . import ept
from .wires import extract

log = logging.getLogger("plmap")
_W = {}


def _init(bucket, cache, S, profile, max_density, outdir, epsg, share_nodes=2.0):
    ept.setup(bucket, cache)
    _W.update(S=S, profile=profile, maxd=max_density, out=outdir, epsg=epsg, share=share_nodes)


def done(outdir, tx, ty, ds):
    fn = os.path.join(outdir, f"{tx}_{ty}.json")
    if not os.path.exists(fn):
        return False
    try:
        d = json.load(open(fn))
    except Exception:
        return False
    return d.get("ds") == ds and not d.get("err")


def _one(item):
    tx, ty, ds, drop_deepest = item[:4]
    S = _W["S"]; fn = os.path.join(_W["out"], f"{tx}_{ty}.json"); t0 = time.time()
    try:
        bbox = (tx * S - 10, ty * S - 10, (tx + 1) * S + 10, (ty + 1) * S + 10)
        if ds.startswith("pc:local:"):
            from . import copc
            p = copc.read_bbox_local(item[4], bbox, _W["epsg"])
        elif ds.startswith("pc:"):
            from . import copc
            p = copc.read_bbox(item[4], bbox, _W["epsg"])
        else:
            p = ept.read_bbox(ds, bbox, _W["epsg"], drop_deepest=drop_deepest, share_nodes=_W["share"])
        if len(p["x"]) < 1000:
            json.dump({"empty": True, "ds": ds}, open(fn, "w")); return tx, ty, "empty", time.time() - t0
        dens = len(p["x"]) / (S + 20) ** 2; thinned = False
        if dens > _W["maxd"]:          # thinning keeps runtime flat on very dense surveys
            keep = np.random.default_rng(tx * 100003 + ty).random(len(p["x"])) < (_W["maxd"] * 0.75 / dens)
            p = {k: v[keep] for k, v in p.items()}; thinned = True
        lines, (Wi, WHi, LIN) = extract(p, _W["profile"])
        np.savez_compressed(fn.replace(".json", ".npz"), xyz=Wi.astype(np.float64), h=WHi.astype(np.float32), lin=LIN.astype(np.float32))
        json.dump({"ds": ds, "thinned": thinned, "npts": int(len(p["x"])), "lines": lines}, open(fn, "w"))
        return tx, ty, "ok", time.time() - t0
    except Exception as e:
        json.dump({"empty": True, "ds": ds, "err": True, "msg": repr(e)[:300]}, open(fn, "w"))
        return tx, ty, "err " + repr(e)[:120], time.time() - t0


def run(cfg, cty, plan, workers=None):
    outdir = cfg.cdir(cty["key"], "tiles", "x"); outdir = os.path.dirname(outdir)
    todo = [p for p in plan if not done(outdir, p[0], p[1], p[2])]
    log.info("%s: %d of %d planned tiles to process", cty["key"], len(todo), len(plan))
    if not todo:
        return 0
    workers = workers or cfg.workers or os.cpu_count()
    args = (cfg.lidar["bucket_url"], cfg.path("cache", "ept"), cfg.tile_size_m, cfg.wire_profile,
            cfg.lidar["max_density"], outdir, cty["epsg"], cfg.lidar.get("share_nodes", 2.0))
    n = err = 0; t0 = time.time()
    with Pool(workers, initializer=_init, initargs=args, maxtasksperchild=200) as pool:
        for tx, ty, st, _dt in pool.imap_unordered(_one, todo, chunksize=1):
            n += 1; err += st.startswith("err")
            if st.startswith("err"):
                log.warning("tile %d_%d %s", tx, ty, st)
            if n % 50 == 0 or n == len(todo):
                el = time.time() - t0
                log.info("%s: %d/%d tiles, %d errors, %.1f tiles/min, eta %.0f min", cty["key"], n, len(todo), err,
                         60 * n / el, (len(todo) - n) / max(n / el, 1e-9) / 60)
    return err
