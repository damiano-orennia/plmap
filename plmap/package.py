"""Write the deliverable: ONE lines-only GeoJSON for the state (every feature a MultiLineString, WGS84),
plus summary and building-coverage CSVs. Low-confidence features are kept in the same file with
confidence = 'low_review' so a single filter separates them."""
import json
import logging
import os
import pickle

import numpy as np
import pandas as pd
import shapely
import shapely.ops
from shapely.geometry import MultiLineString, mapping

from . import align, inputs, network, utility
from .geo import to_wgs, transform
from .lines import mapped_lines

log = logging.getLogger("plmap")
DESC = {"lidar_weak": "weaker lidar wire returns at the same offset as the confirmed line on both sides",
        "single_missing_span": "one span between collinear confirmed lines, no direct evidence",
        "end_snap": "aligned line ends joined", "pole": "OSM or Mapillary poles along the gap only (low confidence)"}
FIELDS = ["line_id", "county", "source", "confidence", "power_type", "osm_power", "name", "lidar_status", "lidar_confirmed_share",
          "lidar_kind", "wire_height_m", "lidar_wire_cover", "lidar_pole_cover", "lidar_contrast", "lidar_survey", "lidar_year",
          "gap_fill", "gap_fill_class", "gap_evidence", "merged_parts", "network_id", "network_km", "utility", "utility_type",
          "utility_overlap"]
# line_id prefixes of items made in align.py, which come without an id
_ID_PREFIX = {"road_bridge": "BR", "corridor_bridge": "CB", "side_switch": "SS"}


def _mls(g, epsg):
    parts = []
    for p in getattr(g, "geoms", [g]):
        if p.geom_type == "Polygon":
            p = p.exterior
        parts += [q for q in getattr(p, "geoms", [p]) if q.geom_type in ("LineString", "LinearRing") and q.length > 0]
    if not parts:
        return None
    m = transform(to_wgs(epsg), MultiLineString([list(q.coords) for q in parts]))
    return mapping(shapely.set_precision(m, 1e-7))


def _nearest(xy, geoms):
    if not len(geoms) or not len(xy):
        return np.full(len(xy), np.inf)
    i, d = shapely.STRtree(geoms).query_nearest(shapely.points(xy), return_distance=True, all_matches=False)
    out = np.full(len(xy), np.inf); out[i[0]] = d; return out


# Files a county's packaged features depend on. If none of them (and none of the code/config below) changed since the
# last package run, the cached features are reused, so re-packaging a state after adding one county takes minutes.
_DEPS = ["lines_final.pkl", "gapfills.pkl", "mapped_scores.parquet", "plan_summary.json",
         "inputs/osm_lines.geojson", "inputs/osm_poles.parquet", "inputs/mapillary_poles.parquet"]


def _fingerprint(cfg, key):
    import hashlib
    import inspect

    from . import lines as _lines
    h = hashlib.sha1()
    for d in _DEPS:
        f = cfg.cdir(key, *d.split("/"))
        h.update(f"{d}:{os.path.getmtime(f) if os.path.exists(f) else 0}:{os.path.getsize(f) if os.path.exists(f) else 0};".encode())
    for mod in (align, inputs, _lines):                 # code that shapes the features
        h.update(inspect.getsource(mod).encode())
    h.update(inspect.getsource(county_features).encode())
    h.update(json.dumps([cfg.get("align"), cfg.thresholds, cfg.get("extra_lines")], sort_keys=True, default=str).encode())
    return h.hexdigest()


def county_features_cached(cfg, cty):
    """county_features() with an on-disk cache in <county>/package_cache.pkl (see _DEPS / _fingerprint)."""
    fn = cfg.cdir(cty["key"], "package_cache.pkl"); fp = _fingerprint(cfg, cty["key"])
    if os.path.exists(fn):
        try:
            c = pickle.load(open(fn, "rb"))
            if c.get("fp") == fp:
                log.info("%s: packaged features unchanged, reusing cache", cty["key"])
                return c["feats"], c["summ"]
        except Exception as e:      # unreadable or old-format cache: rebuild it
            log.info("%s: package cache unreadable (%r); rebuilding", cty["key"], e)
    f, s = county_features(cfg, cty)
    pickle.dump(dict(fp=fp, feats=f, summ=s), open(fn + ".tmp", "wb")); os.replace(fn + ".tmp", fn)
    return f, s


def is_distribution(props):
    """True for the deliverable's line types: power_type 'distribution' or 'distribution (inferred)'. Mapped
    transmission (osm_power = 'line') and 'unknown (high conductors)' lidar lines are not distribution."""
    if props.get("osm_power") == "line":
        return False
    return str(props.get("power_type") or "distribution").startswith("distribution")


def county_features(cfg, cty):
    key = cty["key"]; ep = cty["epsg"]; th = cfg.thresholds; feats = []; ab = key[:6].upper()
    M = pd.read_parquet(cfg.cdir(key, "mapped_scores.parquet"))
    if len(M):
        M["len"] = M.wkt.apply(lambda w: shapely.from_wkt(w).length)
        M["strong"] = (M.cover >= th["strong_cover"]) & (M.contrast >= th["strong_contrast"]) & (M.hag.fillna(0) >= th["min_hag"])
        M["weak"] = (M.cover >= 0.1) & (M.contrast >= 3)
        per = M.groupby("line_id").apply(lambda s: pd.Series({"cov": s.len.sum(), "ss": (s.strong * s.len).sum() / s.len.sum(), "ws": (s.weak * s.len).sum() / s.len.sum()}))
    base_g = []
    for p, g in mapped_lines(cfg, cty):
        gj = _mls(g, ep)
        if gj is None:
            continue
        base_g.append(g); lid = p.get("line_id")
        if len(M) and lid in per.index and per.loc[lid, "cov"] >= 0.5 * g.length:
            r = per.loc[lid]; st = "confirmed" if r.ss >= 0.5 else ("partial" if (r.ss >= 0.2 or r.ws >= 0.5) else "not_confirmed"); cs = round(float(r.ss), 2)
        else:
            st, cs = "no_lidar", None
        pt = {"line": "transmission"}.get(p.get("osm_power"), "distribution") if p.get("osm_power") else p.get("power_type")
        feats.append(dict(role="osm", standard=True, geom=g, props=dict(line_id=lid, county=key, source=p.get("source"), confidence="standard", power_type=pt, osm_power=p.get("osm_power"),
                                     name=p.get("name"), lidar_status=st, lidar_confirmed_share=cs, gap_fill=0)))
    K = pickle.load(open(cfg.cdir(key, "lines_final.pkl"), "rb"))
    lid_g = []
    for i, r in enumerate(K.itertuples()) if len(K) else []:
        gj = _mls(r.final_geom, ep)
        if gj is None:
            continue
        hi = r.tier == "high"
        if hi:
            lid_g.append(r.final_geom)
        h = None if r.hag is None or r.hag != r.hag else round(float(r.hag), 1)
        # Pole chains are scored on 30 m bins with pole-height returns, not on 2 m wire bins: their `cover` is the share
        # of 30 m bins with poles (often 2 of 3 on a 100 m piece = 0.67). It goes to lidar_pole_cover; no wire cover.
        pole = r.kind == "road_side_poles"
        feats.append(dict(role="lidar", standard=hi, geom=r.final_geom, props=dict(line_id=f"{ab}-LID-{i:05d}", county=key, source="Lidar (USGS 3DEP)", confidence="standard" if hi else "low_review",
                                     power_type="distribution (inferred)" if (h or 0) < th["high_conductor_m"] else "unknown (high conductors)",
                                     lidar_kind=r.kind, wire_height_m=h, lidar_wire_cover=None if pole else round(float(r.cover), 2),
                                     lidar_pole_cover=round(float(r.cover), 2) if pole else None, lidar_contrast=round(float(r.contrast), 1),
                                     lidar_status="confirmed" if hi else r.tier, gap_fill=0)))
    A = pickle.load(open(cfg.cdir(key, "gapfills.pkl"), "rb")) if os.path.exists(cfg.cdir(key, "gapfills.pkl")) else pd.DataFrame()
    fill_g, rows = [], {}
    for i, r in enumerate(A.itertuples()) if len(A) else []:
        gj = _mls(r.geom, ep)
        if gj is None:
            continue
        low = r.gap_class == "pole"
        if not low:
            fill_g.append(r.geom)
        rows[r.gap_class] = rows.get(r.gap_class, 0) + r.geom.length / 1000
        feats.append(dict(role="fill", standard=not low, geom=r.geom, props=dict(line_id=f"{ab}-GF-{i:05d}", county=key, source="Gap fill", confidence="low_review" if low else "standard",
                                     power_type="distribution (inferred)", lidar_wire_cover=None if r.cover != r.cover else round(float(r.cover), 2),
                                     lidar_contrast=None if r.contrast != r.contrast else round(float(r.contrast), 1),
                                     gap_fill=1, gap_fill_class=r.gap_class, gap_evidence=DESC.get(r.gap_class))))
    if (cfg.get("align") or {}).get("enabled", True):
        ac = cfg.get("align") or {}
        poles = None
        if ac.get("pole_evidence", True):
            _, op = inputs.osm_county(cfg, cty); mp = inputs.mapillary_poles(cfg, cty)
            poles = np.vstack([op[["x", "y"]].values if len(op) else np.zeros((0, 2)), mp[["x", "y"]].values if len(mp) else np.zeros((0, 2))])
        feats, ast = align.align(feats, inputs.roads(cfg, cty), bridge=ac.get("bridge", True), poles=poles)
        log.info("%s alignment: %s", key, {k: round(v, 1) if isinstance(v, float) else v for k, v in ast.items()})
        n = 0
        for f in feats:
            if f["props"].get("merged_parts"):
                f["props"]["line_id"] = f"{ab}-LN-{n:05d}"; n += 1
        nb = {}
        for f in feats:
            gc = f["props"].get("gap_fill_class")
            if (gc == "road_bridge" and not f["props"].get("merged_parts")) or not f["props"].get("line_id"):
                pre = _ID_PREFIX.get(gc, "GF2"); k = nb.get(pre, 0); nb[pre] = k + 1
                f["props"]["line_id"] = f"{ab}-{pre}-{k:05d}"
    _unique_ids(feats)
    _add_survey(cfg, cty, feats)
    out = []
    for f in feats:
        gj = _mls(f["geom"], ep)
        if gj is not None:
            out.append(dict(props=f["props"], geom=gj))
    feats = out
    B = inputs.buildings(cfg, cty); xy = B[["x", "y"]].values
    osm_dist = [g for p, g in mapped_lines(cfg, cty) if p.get("osm_power") in ("minor_line", "cable")]
    d0 = _nearest(xy, base_g); d1 = np.minimum(d0, _nearest(xy, lid_g)); d2 = np.minimum(d1, _nearest(xy, fill_g))
    summ = dict(county=key, lidar_km=round(sum(g.length for g in lid_g) / 1000, 1),
                lidar_borderline_km=round(K[K.tier != "high"].km.sum(), 1) if len(K) else 0.0,
                **{f"fill_{k}_km": round(v, 1) for k, v in sorted(rows.items())},
                osm_distribution_km=round(sum(g.length for g in osm_dist) / 1000, 1),
                buildings=len(xy), bldg_within100m_mapped=round(float((d0 <= 100).mean()), 3) if len(xy) else None,
                bldg_within100m_with_lidar=round(float((d1 <= 100).mean()), 3) if len(xy) else None,
                bldg_within100m_with_fills=round(float((d2 <= 100).mean()), 3) if len(xy) else None,
                lidar_surveys=";".join(json.load(open(cfg.cdir(key, "plan_summary.json")))["datasets"]))
    return feats, summ


def _unique_ids(feats):
    """A line split during alignment keeps its properties on both pieces; give repeats a suffix (-2, -3, ...)."""
    seen = {}
    for f in feats:
        lid = f["props"].get("line_id")
        if lid in seen:
            seen[lid] += 1; f["props"]["line_id"] = f"{lid}-{seen[lid]}"
        else:
            seen[lid] = 1


def flight_year(name):
    """Year the survey was flown: the first year in its name (USGS_LPC_PA_Dauphin_2016_LAS_2017 -> 2016,
    PA_17County_D24 -> 2024). plan.survey_year takes the last one (processing year) to rank surveys."""
    import re
    m = re.findall(r"(?:19|20)\d\d", name or "")
    if m:
        return int(m[0])
    m = re.search(r"_[A-Z](\d\d)$", name or "")
    return 2000 + int(m.group(1)) if m else None


def _add_survey(cfg, cty, feats):
    """lidar_survey / lidar_year of every lidar-derived feature: the survey of the tile holding its midpoint."""
    fn = cfg.cdir(cty["key"], "plan.json")
    if not os.path.exists(fn):
        return
    S = cfg.tile_size_m; ds = {(p[0], p[1]): p[2] for p in json.load(open(fn))}
    for f in feats:
        if f["role"] == "osm":
            continue
        m = f["geom"].interpolate(0.5, normalized=True) if f["geom"].geom_type == "LineString" else f["geom"].representative_point()
        d = ds.get((int(m.x // S), int(m.y // S)))
        if d:
            name = d[3:].split("/")[-1] if d.startswith("pc:") else d
            f["props"]["lidar_survey"] = name; f["props"]["lidar_year"] = flight_year(name)


def dedupe_across_counties(feats, buf=6.0, frozen=frozenset()):
    """Drop lidar lines and gap fills that duplicate a line already kept from a neighbouring county
    (tiles on a county boundary are processed by both counties). Works on GeoJSON-like features in WGS84,
    in CONUS Albers (EPSG:5070) so counties in different UTM zones compare correctly. A feature is dropped
    when more than half of it lies within `buf` m of kept lidar/gap-fill features from other counties.
    Features whose line_id is in `frozen` (a base release, see base_counties) are final: they are never dropped, and
    only the other features are compared with them."""
    from shapely.geometry import shape

    from .geo import tf
    T = tf(4326, 5070).transform
    cand = [i for i, f in enumerate(feats) if f["properties"].get("source") == "Gap fill" or str(f["properties"].get("source", "")).startswith("Lidar")]
    # frozen (base) features first, so every new feature is compared with all of them
    cand.sort(key=lambda i: feats[i]["properties"].get("line_id") not in frozen)
    G = [transform(T, shape(feats[i]["geometry"])) for i in cand]
    C = [feats[i]["properties"].get("county") for i in cand]
    fz = [feats[i]["properties"].get("line_id") in frozen for i in cand]
    tree = shapely.STRtree(G); kept = np.zeros(len(G), bool); drop = set()
    for k, g in enumerate(G):
        if fz[k]:
            kept[k] = True; continue
        nb = [j for j in tree.query(g.buffer(buf)) if j < k and kept[j] and C[j] != C[k]]
        if nb and g.length > 0 and g.intersection(shapely.union_all([G[j].buffer(buf) for j in nb])).length > 0.5 * g.length:
            drop.add(cand[k]); continue
        kept[k] = True
    log.info("cross-county de-duplication dropped %d of %d lidar/gap-fill features", len(drop), len(cand))
    return [f for i, f in enumerate(feats) if i not in drop]


def join_across_counties(feats, ctys, snap_m=15.0, near_m=300.0, frozen=frozenset()):
    """Counties are aligned one at a time, so a line that crosses a county boundary ends up as two
    features whose ends may not meet. For standard lidar / gap-fill / merged lines with an end within
    near_m of a county boundary: join it to another county's line end within snap_m (both move to the
    midpoint), or extend it onto another county's line ahead of it within snap_m. Two features whose line_ids are both in
    `frozen` (a base release) were joined, or not, when that release was made: they are not joined again."""
    from shapely.geometry import Point, shape

    from .geo import tf
    T = tf(4326, 5070).transform; Bk = tf(5070, 4326).transform
    bnd = transform(T, shapely.union_all([c["geom"].boundary for c in ctys]))
    idx = [i for i, f in enumerate(feats) if f["properties"].get("confidence") == "standard"
           and (f["properties"].get("source") == "Gap fill" or str(f["properties"].get("source", "")).startswith("Lidar"))]
    G = {i: transform(T, shape(feats[i]["geometry"])) for i in idx}
    ends = []   # (feature, part, end, xy)
    for i in idx:
        for pi, p in enumerate(G[i].geoms):
            for e in (0, -1):
                xy = p.coords[e]
                if Point(xy).distance(bnd) <= near_m:
                    ends.append((i, pi, e, xy))
    if not ends:
        return feats, 0
    P = shapely.points([e[3] for e in ends]); TP = shapely.STRtree(P)
    allG = [G[i] for i in idx]; TG = shapely.STRtree(allG); cty_of = {i: feats[i]["properties"]["county"] for i in idx}
    fz = {i: feats[i]["properties"].get("line_id") in frozen for i in idx}
    moved = {}; n = 0; done = set()

    def setpt(i, pi, e, xy):
        parts = [list(q.coords) for q in G[i].geoms]; parts[pi][e] = xy
        G[i] = shapely.MultiLineString(parts); moved[i] = True
    for k, (i, pi, e, xy) in enumerate(ends):
        if k in done:
            continue
        nb = [j for j in TP.query(P[k].buffer(snap_m)) if j != k and j not in done and cty_of[ends[j][0]] != cty_of[i]
              and P[j].distance(P[k]) <= snap_m and not (fz[i] and fz[ends[j][0]])]
        if nb:
            j = min(nb, key=lambda j: P[j].distance(P[k])); m = ((xy[0] + ends[j][3][0]) / 2, (xy[1] + ends[j][3][1]) / 2)
            setpt(i, pi, e, m); setpt(*ends[j][:3], m); done.update((k, j)); n += 1; continue
        cand = [idx[j] for j in TG.query(P[k].buffer(snap_m)) if cty_of[idx[j]] != cty_of[i] and G[idx[j]].distance(P[k]) <= snap_m
                and not (fz[i] and fz[idx[j]])]
        if cand:
            c = min(cand, key=lambda c: G[c].distance(P[k]))
            q = shapely.ops.nearest_points(G[c], P[k])[0]
            setpt(i, pi, e, q.coords[0]); done.add(k); n += 1
    for i in moved:
        feats[i]["geometry"] = mapping(shapely.set_precision(transform(Bk, G[i]), 1e-7))
    log.info("cross-county joins: %d line ends joined across county boundaries", n)
    return feats, n


def _final_km(feats):
    """km per county of the delivered features, by kind (computed in CONUS Albers, EPSG:5070)."""
    from shapely.geometry import shape

    from .geo import tf
    T = tf(4326, 5070).transform; km = {}
    for f in feats:
        p = f["properties"]; s = str(p.get("source") or ""); std = p.get("confidence") == "standard"
        if s.startswith("Lidar") and p.get("gap_fill_class") != "combined":
            k = "lidar_standard_km" if std else "lidar_low_review_km"
        elif s == "Gap fill":
            k = "gap_fill_standard_km" if std else "gap_fill_low_review_km"
        elif "+" in s or p.get("gap_fill_class") == "combined":
            k = "combined_standard_km" if std else "combined_low_review_km"
        else:
            k = "mapped_km"
        d = km.setdefault(p.get("county"), {}); d[k] = d.get(k, 0.0) + transform(T, shape(f["geometry"])).length / 1000
        d["features"] = d.get("features", 0) + 1; d["features_standard"] = d.get("features_standard", 0) + std
    return km


def validate_ids(feats):
    """Every feature must have a unique, non-null line_id (checked on export)."""
    ids = [f["properties"].get("line_id") for f in feats]
    miss = sum(i is None for i in ids)
    dup = [k for k, n in __import__("collections").Counter(i for i in ids if i).items() if n > 1]
    if miss or dup:
        raise ValueError(f"line_id check failed: {miss} missing, {len(dup)} duplicated (e.g. {dup[:3]})")


def _clean(v):
    """JSON-safe property value: NaN (e.g. a missing OSM name read through pandas) becomes null; numpy scalars become
    Python numbers. Plain json.dump would write NaN, which strict GeoJSON readers reject."""
    if isinstance(v, (float, np.floating)):
        return None if np.isnan(v) else float(v)
    if isinstance(v, np.integer):
        return int(v)
    return v


_BASE = {}


def base_counties(cfg):
    """Counties taken from a frozen earlier release (config `base: {geojson, summary}`): {key: (feats, summ)}.

    Used to rebuild a release when the per-county work files are gone (e.g. after a workspace reset): the earlier
    release's final features and summary rows stand in for county_features() of those counties. A county with its
    own lines_final.pkl always wins over the base."""
    b = cfg.get("base") or {}
    if not b.get("geojson"):
        return {}
    k = (b["geojson"], b.get("summary"))
    if k not in _BASE:
        F = json.load(open(b["geojson"]))["features"]
        S = pd.read_csv(b["summary"]) if b.get("summary") else pd.DataFrame(columns=["county"])
        cols = ["county", "lidar_km", "lidar_borderline_km", "osm_distribution_km", "buildings", "bldg_within100m_mapped",
                "bldg_within100m_with_lidar", "bldg_within100m_with_fills", "lidar_surveys"] + [c for c in S.columns if c.startswith("fill_")]
        out = {}
        for f in F:
            c = f["properties"].get("county")
            out.setdefault(c, ([], None))[0].append(dict(props=dict(f["properties"]), geom=f["geometry"]))
        for r in S.to_dict("records"):
            if r["county"] in out:
                out[r["county"]] = (out[r["county"]][0], {c: (None if r.get(c) != r.get(c) else r.get(c)) for c in cols if c in r})
        _BASE[k] = {c: v for c, v in out.items() if v[1] is not None}
        log.info("base release %s: %d counties, %d features", b["geojson"], len(_BASE[k]), len(F))
    return _BASE[k]


def is_finished(cfg, key):
    return os.path.exists(cfg.cdir(key, "lines_final.pkl")) or key in base_counties(cfg)


def package(cfg, ctys):
    """Package every finished county into <STATE>_power_lines.geojson + <STATE>_summary_by_county.csv.

    Per county (cached, see county_features_cached): mapped lines, lidar lines and gap fills -> align.align().
    Then across counties: duplicates on shared boundary tiles are dropped and line ends meeting at a county
    boundary are joined. With output.distribution_only (default true) only distribution lines are written;
    transmission lines are still used during alignment as context (see align.py). Then (network.py) lines are clipped
    to the processed counties and labelled by location (output.clip_to_processed), line ends are snapped into a
    network with a node/edge table (network.enabled), and line_ids are checked (unique, non-null)."""
    out, summ = [], []
    done = [c for c in ctys if is_finished(cfg, c["key"])]
    base = base_counties(cfg)
    for c in ctys:
        if c not in done:
            log.warning("%s not finished; skipped in package", c["key"]); continue
        if not os.path.exists(cfg.cdir(c["key"], "lines_final.pkl")):
            f, s = base[c["key"]]; log.info("%s: from the base release (%d features)", c["key"], len(f))
        else:
            f, s = county_features_cached(cfg, c)
        out += f; summ.append(s)
    feats = [{"type": "Feature", "properties": {k: _clean(x["props"].get(k)) for k in FIELDS}, "geometry": x["geom"]} for x in out]
    # features of a base release are final as delivered: the cross-county steps only relate new features to them
    frozen = frozenset(x["props"].get("line_id") for c in done if not os.path.exists(cfg.cdir(c["key"], "lines_final.pkl"))
                       for x in base.get(c["key"], ([], None))[0])
    if frozen:
        log.info("base release: %d features kept as delivered", len(frozen))
    feats = dedupe_across_counties(feats, frozen=frozen)
    if (cfg.get("align") or {}).get("enabled", True):
        feats, _ = join_across_counties(feats, done, frozen=frozen)
        feats = dedupe_across_counties(feats, frozen=frozen)      # joins move line ends; a few boundary pieces become duplicates
    if (cfg.get("output") or {}).get("distribution_only", True):
        n0 = len(feats); feats = [f for f in feats if is_distribution(f["properties"])]
        log.info("distribution only: %d non-distribution lines left out", n0 - len(feats))
    oc = cfg.get("output") or {}
    if oc.get("clip_to_processed", True):
        feats, _ = network.clip_to_counties(feats, done, frozen=frozen)
    nc = cfg.get("network") or {}
    if nc.get("enabled", True):
        feats, nodes, edges, _ = network.build(feats, frozen=frozen, **{k: v for k, v in nc.items() if k != "enabled"})
    validate_ids(feats)
    ut = utility.territories(cfg, done)
    if ut:
        ukm = utility.assign(feats, ut, frozen=frozen)
        pd.DataFrame([dict(utility=k, **{x: round(y, 1) for x, y in v.items()}) for k, v in ukm.items()]).sort_values(
            "km", ascending=False).to_csv(cfg.path("output", f"{cfg.state}_km_by_utility.csv"), index=False)
    fn = cfg.path("output", f"{cfg.state}_power_lines.geojson")
    types = {f["geometry"]["type"] for f in feats}
    assert types <= {"MultiLineString"}, types
    if nc.get("enabled", True):
        network.write_tables(feats, nodes, edges, cfg.path("output", f"{cfg.state}_network_nodes.csv"),
                             cfg.path("output", f"{cfg.state}_network_edges.csv"))
    json.dump({"type": "FeatureCollection", "name": f"{cfg.state}_power_lines", "features": feats}, open(fn + ".tmp", "w"), allow_nan=False)
    os.replace(fn + ".tmp", fn)
    S = pd.DataFrame(summ)
    if len(S):
        K = pd.DataFrame.from_dict(_final_km(feats), orient="index").round(1)
        S = S.merge(K, left_on="county", right_index=True, how="left")
        if nc.get("enabled", True):
            S = S.merge(pd.DataFrame.from_dict(network.county_stats(feats), orient="index"), left_on="county", right_index=True, how="left")
    S.to_csv(cfg.path("output", f"{cfg.state}_summary_by_county.csv"), index=False)
    log.info("wrote %s: %d features (%s)", fn, len(feats), ",".join(sorted(types)))
    return fn
