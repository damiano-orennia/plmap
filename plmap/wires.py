"""Per-tile wire detection from a classified lidar point cloud.

Steps: height above ground (HAG) from ground-class points -> isolated elevated returns (wires hang in
open air; trees and roofs are dense and have returns beneath) -> local 2D linearity -> Hough lines.

Two isolation profiles:
  canopy - validated in Pennsylvania (5-13 pts/m2, heavy tree cover). Counts elevated returns within 3 m.
  arid   - validated in Nevada (sparse vegetation). Counts returns within 1 m and directly below.
Using "arid" in a wooded state lets tree canopy through; using "canopy" in desert may lose some recall.
"""
import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import cKDTree
from skimage.transform import probabilistic_hough_line


def hag(p, res=1.0):
    x0, y0 = p["x"].min(), p["y"].min()
    g = p["c"] == 2
    nx = int((p["x"].max() - x0) / res) + 1; ny = int((p["y"].max() - y0) / res) + 1
    ix = ((p["x"] - x0) / res).astype(int); iy = ((p["y"] - y0) / res).astype(int)
    s = np.zeros((ny, nx)); n = np.zeros((ny, nx))
    np.add.at(s, (iy[g], ix[g]), p["z"][g]); np.add.at(n, (iy[g], ix[g]), 1)
    dtm = np.full((ny, nx), np.nan); dtm[n > 0] = s[n > 0] / n[n > 0]
    m = np.isnan(dtm)
    if m.all():
        return np.full(len(p["x"]), np.nan)
    if m.any():
        idx = ndi.distance_transform_edt(m, return_distances=False, return_indices=True)
        dtm = dtm[tuple(idx)]
    dtm = ndi.uniform_filter(dtm, 3)
    return p["z"] - dtm[iy, ix]


def _isolated_canopy(p, h, hmin=5.0):
    ng = p["c"] != 2
    E = ng & (h > hmin) & (h < 35)
    X = np.column_stack([p["x"][E], p["y"][E], p["z"][E]]); H = h[E]
    if len(X) == 0:
        return X, H
    A = ng & (h > 2)
    n3 = cKDTree(np.column_stack([p["x"][A], p["y"][A]])).query_ball_point(X[:, :2], r=3.0, return_length=True)
    low = ng & (h > 0.3) & (h < hmin - 1.5)
    nb = (cKDTree(np.column_stack([p["x"][low], p["y"][low]])).query_ball_point(X[:, :2], r=1.5, return_length=True)
          if low.any() else np.zeros(len(X), int))
    w = (n3 <= 10) & (nb <= 3)
    return X[w], H[w]


def _isolated_arid(p, h):
    nz = (p["c"] != 2) & (h > 0.3)
    x0, y0 = p["x"].min(), p["y"].min()
    gx = (p["x"] - x0).astype(np.int32); gy = (p["y"] - y0).astype(np.int32)
    G = np.zeros((gy.max() + 1, gx.max() + 1), np.int32); np.add.at(G, (gy[nz], gx[nz]), 1)
    G3 = ndi.uniform_filter(G.astype(np.float32), 3) * 9
    Eall = (p["c"] != 2) & (h > 3.5) & (h < 35)
    E = Eall & (G3[gy, gx] <= 45)
    X = np.column_stack([p["x"][E], p["y"][E], p["z"][E]]); H = h[E]
    if len(X) == 0:
        return X, H
    cnt = cKDTree(np.column_stack([p["x"][Eall], p["y"][Eall], p["z"][Eall]])).query_ball_point(X, r=1.0, return_length=True)
    below = cKDTree(np.column_stack([p["x"][nz], p["y"][nz]])).query_ball_point(X[:, :2], r=0.75, return_length=True)
    w = (cnt <= 6) & (below <= 6)
    return X[w], H[w]


def wire_points(p, h, profile="canopy"):
    """Returns (xyz, hag, linearity) of candidate wire returns."""
    X, H = _isolated_canopy(p, h) if profile == "canopy" else _isolated_arid(p, h)
    if len(X) < 10:
        return X, H, np.zeros(len(X))
    tt = cKDTree(X[:, :2]); d, idx = tt.query(X[:, :2], k=10, distance_upper_bound=4.0)
    valid = np.isfinite(d); nn = valid.sum(1)
    idx = np.where(valid, idx, np.arange(len(X))[:, None])
    Q = X[idx][:, :, :2]; wts = valid[:, :, None]
    mu = (Q * wts).sum(1, keepdims=True) / np.maximum(nn, 1)[:, None, None]; Q = (Q - mu) * wts
    C = np.einsum("nki,nkj->nij", Q, Q) / np.maximum(nn, 1)[:, None, None]
    s = np.sqrt(np.maximum(np.linalg.eigvalsh(C), 1e-12))
    lin = np.where(nn >= 3, 1 - s[:, 0] / s[:, 1], 0)
    return X, H, lin


def merge_segments(segs, ang=6, off=2.5, gap=12):
    segs = [np.array(s, float) for s in segs]
    changed = True
    while changed:
        changed = False; out = []; used = [False] * len(segs)
        for i in range(len(segs)):
            if used[i]:
                continue
            a = segs[i]
            for j in range(i + 1, len(segs)):
                if used[j]:
                    continue
                b = segs[j]; da = a[1] - a[0]; db = b[1] - b[0]
                la = np.hypot(*da); lb = np.hypot(*db)
                if la == 0 or lb == 0:
                    continue
                u = da / la
                if abs(u @ db) / lb < np.cos(np.radians(ang)):
                    continue
                n = np.array([-u[1], u[0]])
                if max(abs((b[0] - a[0]) @ n), abs((b[1] - a[0]) @ n)) > off:
                    continue
                tb = sorted([(b[0] - a[0]) @ u, (b[1] - a[0]) @ u])
                if tb[0] > la + gap or tb[1] < -gap:
                    continue
                a = np.array([a[0] + u * min(0, tb[0]), a[0] + u * max(la, tb[1])]); used[j] = True; changed = True
            out.append(a); used[i] = True
        segs = out
    return segs


def score_segment(a, b, W, WH, tW):
    d = b - a; L = np.hypot(*d); u = d / L; n = np.array([-u[1], u[0]])
    cand = tW.query_ball_point((a + b) / 2, r=L / 2 + 5)
    if not cand:
        return None
    cand = np.array(cand); P = W[cand, :2] - a
    t = P @ u; o = P @ n
    inb = (t >= 0) & (t <= L)
    core = inb & (np.abs(o) < 0.8); side = inb & (np.abs(o) >= 1.5) & (np.abs(o) < 5)
    if core.sum() < 8:
        return None
    bins = np.zeros(int(L // 2) + 1, bool); bins[(t[core] // 2).astype(int)] = True
    tc = t[core]
    return dict(a=a + u * tc.min(), b=a + u * tc.max(), n_pts=int(core.sum()), cover=float(bins.mean()),
                contrast=float(core.sum() / (side.sum() + 1)), hag_med=float(np.median(WH[cand[core]])))


def extract(p, profile="canopy", res=0.5):
    """Returns (lines, (xyz, hag, linearity)). Lines are Hough candidates scored along their own axis."""
    h = hag(p)
    if np.isnan(h).all():
        return [], (np.zeros((0, 3)), np.zeros(0), np.zeros(0))
    Wi, WHi, LIN = wire_points(p, h, profile)
    k = LIN > 0.8; W, WH = Wi[k], WHi[k]
    lines = []
    if len(W) >= 10:
        x0, y0 = p["x"].min(), p["y"].min()
        nx = int((p["x"].max() - x0) / res) + 1; ny = int((p["y"].max() - y0) / res) + 1
        img = np.zeros((ny, nx), bool)
        img[((W[:, 1] - y0) / res).astype(int), ((W[:, 0] - x0) / res).astype(int)] = True
        segs = probabilistic_hough_line(img, threshold=8, line_length=int(25 / res), line_gap=int(9 / res), rng=0)
        segs = merge_segments([[(x0 + a * res, y0 + b * res), (x0 + c * res, y0 + d * res)] for (a, b), (c, d) in segs])
        tW = cKDTree(W[:, :2])
        for s in segs:
            r = score_segment(s[0], s[1], W, WH, tW)
            if r is None or np.hypot(*(r["b"] - r["a"])) < 30:
                continue
            r["coords"] = [tuple(r.pop("a")), tuple(r.pop("b"))]
            lines.append(r)
    return lines, (Wi, WHi, LIN)
