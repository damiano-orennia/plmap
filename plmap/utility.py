"""Electric utility of each line, from the HIFLD "Electric Retail Service Territories" polygons.

HIFLD Open went offline on 26 Aug 2025. PNNL still serves the layer (with the HIFLD fields) as an ArcGIS feature
service; `download` saves the territories that touch a bounding box as GeoJSON in the state's inputs folder.
Territories overlap and many are coarse: most were built from whole Census counties, so a borough's municipal system
can be drawn as its entire county (Lansdale = all of Montgomery), and co-ops overlap investor-owned utilities county by
county. Rule, for the territory holding the line's midpoint:
  1. a municipal territory smaller than MUNI_MAX_KM2 (a real town outline, not a county placeholder);
  2. otherwise the smallest investor-owned territory;
  3. otherwise the smallest other territory (co-op, other);
  4. otherwise (only a municipal county placeholder holds it, e.g. inside a hole of the investor-owned territory) that
     municipal system.
`utility_overlap` lists the co-ops (and investor-owned utilities, under rule 1) that also contain the midpoint.
Vintage: EIA-861 based, validated 2018, published 2021.
"""
import json
import logging
import os

import numpy as np
import shapely
from shapely.geometry import shape

from .geo import tf, transform

log = logging.getLogger("plmap")
MUNI_MAX_KM2 = 150.0
SERVICE = "https://eedgis.pnnl.gov/arcgis/rest/services/Hosted/Electric_Service_Territories/FeatureServer/0/query"


def download(bbox_wgs84, out):
    """Territories intersecting bbox (lon0, lat0, lon1, lat1) -> GeoJSON file `out`."""
    import requests
    base = dict(geometry=",".join(map(str, bbox_wgs84)), geometryType="esriGeometryEnvelope", inSR=4326,
                spatialRel="esriSpatialRelIntersects", outFields="id,name,state,type,holding_co,source,sourcedate,val_date",
                outSR=4326, f="geojson")
    ids = requests.get(SERVICE, params=dict(base, returnIdsOnly="true", f="json"), timeout=120).json().get("objectIds") or []
    feats = []
    for i in range(0, len(ids), 20):
        r = requests.get(SERVICE, params=dict(base, objectIds=",".join(map(str, ids[i:i + 20]))), timeout=300)
        r.raise_for_status(); feats += r.json()["features"]
    json.dump({"type": "FeatureCollection", "features": feats}, open(out + ".tmp", "w")); os.replace(out + ".tmp", out)
    log.info("utility territories: %d saved to %s", len(feats), out)
    return out


def territories(cfg, ctys):
    """Path of the territories GeoJSON: config utility.territories, or <workdir>/<STATE>/inputs/retail_territories.geojson
    (downloaded once for the bbox of the counties). None when utility.enabled is false."""
    uc = cfg.get("utility") or {}
    if not uc.get("enabled", True):
        return None
    fn = uc.get("territories") or cfg.path("inputs", "retail_territories.geojson")
    if not os.path.exists(fn):
        b = np.array([c["geom"].bounds for c in ctys])
        download((b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max()), fn)
    return fn


def assign(feats, fn, frozen=frozenset()):
    """Set properties.utility (territory name) and utility_type on each feature; returns km by utility.
    Features whose line_id is in `frozen` (a base release) keep the utility they were delivered with (the territory
    service changes over time) and are counted under it."""
    T = tf(4326, 5070).transform
    Z = [f for f in json.load(open(fn))["features"] if f.get("geometry")]
    polys = [transform(T, shape(z["geometry"])).buffer(0) for z in Z]
    area = np.array([p.area for p in polys]) / 1e6; tree = shapely.STRtree(polys)
    typ = [str(z["properties"].get("type") or "").upper() for z in Z]
    rank = [0 if (t == "MUNICIPAL" and a < MUNI_MAX_KM2) else 1 if t == "INVESTOR OWNED" else 3 if t == "MUNICIPAL" else 2
            for t, a in zip(typ, area)]      # 3 = municipal county placeholder: never chosen
    G = [transform(T, shape(f["geometry"])) for f in feats]
    mids = shapely.points([(g.geoms[0] if hasattr(g, "geoms") else g).interpolate(0.5, normalized=True).coords[0] for g in G])
    a, b = tree.query(mids, predicate="within")
    hits = {}
    for i, j in zip(a, b):
        hits.setdefault(i, []).append(j)
    best, other = {}, {}
    for i, js in hits.items():
        ok = [j for j in js if rank[j] < 3] or js      # only county placeholders hold it: take the smallest of those
        j = min(ok, key=lambda j: (rank[j], area[j])); best[i] = j
        other[i] = sorted({Z[k]["properties"].get("name") for k in ok if k != j and rank[k] in (1, 2)})
    km = {}
    for i, f in enumerate(feats):
        if f["properties"].get("line_id") in frozen:
            name = f["properties"].get("utility")
        else:
            j = best.get(i)
            name = Z[j]["properties"].get("name") if j is not None else None
            f["properties"]["utility"] = name
            f["properties"]["utility_type"] = Z[j]["properties"].get("type") if j is not None else None
            f["properties"]["utility_overlap"] = "; ".join(other.get(i, [])) or None
        d = km.setdefault(name or "(none)", {"km": 0.0, "standard_km": 0.0, "features": 0})
        d["km"] += G[i].length / 1000; d["features"] += 1
        d["standard_km"] += G[i].length / 1000 if f["properties"].get("confidence") == "standard" else 0
    log.info("utility: %d of %d lines inside a territory", len(best), len(feats))
    return km
