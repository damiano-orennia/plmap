"""Corridor evidence: how much wire signal lies along a given line (road side, mapped line, gap)."""
import glob
import os

import numpy as np
import shapely
from scipy.spatial import cKDTree


class Evidence:
    """Loads wire points from tile outputs (optionally only tiles within `tbox`), drops returns within
    1.5 m of a building footprint and below `min_hag` (roof eaves are the main false positive)."""

    def __init__(self, tile_dir, S, bmask=None, cov=None, tbox=None, min_hag=4.5, binm=2.0, minlin=0.6):
        xs, hs, ls, tiles = [], [], [], []
        for f in glob.glob(os.path.join(tile_dir, "*.npz")):
            tx, ty = map(int, os.path.basename(f)[:-4].split("_"))
            if tbox is not None and not (tbox[0] <= tx <= tbox[2] and tbox[1] <= ty <= tbox[3]):
                continue
            z = np.load(f); xs.append(z["xyz"][:, :2]); hs.append(z["h"]); ls.append(z["lin"]); tiles.append((tx, ty))
        if not xs:
            xs, hs, ls = [np.zeros((0, 2))], [np.zeros(0)], [np.zeros(0)]
        self.S = S; self.binm = binm; self.minlin = minlin   # cover bin length; larger for surveys whose wires return as sparse dots
        self.xy = np.concatenate(xs); self.h = np.concatenate(hs); self.lin = np.concatenate(ls)
        self.tiles = set(tiles)
        self.cov = None
        if cov is not None:
            self.cbb, self.cov = cov
        keep = self.h >= min_hag
        if bmask is not None and len(bmask) and len(self.xy):
            tb = shapely.STRtree(shapely.buffer(bmask, 1.5))
            pi, _ = tb.query(shapely.points(self.xy), predicate="intersects")
            keep[np.unique(pi)] = False
        self.xy, self.h, self.lin = self.xy[keep], self.h[keep], self.lin[keep]
        self.tree = cKDTree(self.xy) if len(self.xy) else None

    def covered(self, geom):
        """True when the whole geometry lies in processed tiles (and in lidar coverage, if a grid is given)."""
        S = self.S
        b = geom.boundary if geom.geom_type == "Polygon" else geom
        pts = np.array([b.interpolate(s).coords[0] for s in np.arange(0, b.length + 1, 10)])
        if self.cov is not None:
            ix = ((pts[:, 0] - self.cbb[0]) / 50).astype(int); iy = ((pts[:, 1] - self.cbb[1]) / 50).astype(int)
            ny, nx = self.cov.shape
            if (ix < 0).any() or (iy < 0).any() or (ix >= nx).any() or (iy >= ny).any() or not self.cov[iy, ix].all():
                return False
        return {(int(x // S), int(y // S)) for x, y in pts} <= self.tiles

    def score(self, line, lo=-8, hi=8, core=1.0, binm=None, minlin=None, fixed=None):
        """Wire evidence along `line` between lateral offsets lo..hi (left of direction = +).
        cover    = share of binm (default 2 m) bins along the line with a wire return at the best offset
        contrast = returns at that offset vs. background more than 4 m away
        offset   = the best lateral offset (m); hag = median wire height (m)."""
        L = line.length; binm = binm or self.binm; minlin = self.minlin if minlin is None else minlin
        empty = dict(cover=0.0, contrast=0.0, n=0, offset=None, hag=None, len=L)
        if L < 10:
            return None
        if self.tree is None:
            return empty
        r = max(abs(lo), abs(hi)) + 2
        idx = set()
        for d in np.arange(0, L + 1, r):
            idx.update(self.tree.query_ball_point(line.interpolate(d).coords[0], r=r * 1.5))
        if not idx:
            return empty
        idx = np.array(sorted(idx)); idx = idx[self.lin[idx] >= minlin]
        if len(idx) == 0:
            return empty
        P = self.xy[idx]
        t = shapely.line_locate_point(line, shapely.points(P))
        proj = np.array([line.interpolate(v).coords[0] for v in t])
        tp = (np.array([line.interpolate(min(v + 0.5, L)).coords[0] for v in t])
              - np.array([line.interpolate(max(v - 0.5, 0)).coords[0] for v in t]))
        nrm = np.column_stack([-tp[:, 1], tp[:, 0]]); nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-9
        o = ((P - proj) * nrm).sum(1)
        inb = (t > 0.5) & (t < L - 0.5) & (o >= lo) & (o <= hi)
        if inb.sum() == 0:
            return empty
        t, o, hh = t[inb], o[inb], self.h[idx][inb]
        if fixed is None:
            hb = np.arange(lo, hi + 0.5, 0.5); hc, _ = np.histogram(o, hb)
            pk = hb[np.argmax(np.convolve(hc, np.ones(4), "same"))] + 0.25
        else:
            pk = fixed
        c = np.abs(o - pk) < core
        nb = max(int(L // binm), 1); bins = np.zeros(nb, bool); bins[np.minimum((t[c] // binm).astype(int), nb - 1)] = True
        far = np.abs(o - pk) >= 4.0; other = far.sum() / max((hi - lo) - 8.0, 1) * 2 * core
        return dict(cover=float(bins.mean()), contrast=float(c.sum() / (other + 1)), n=int(c.sum()), offset=float(pk),
                    hag=float(np.median(hh[c])) if c.any() else None, len=L)
