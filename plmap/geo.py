"""CRS helpers. Each county is processed in its own UTM zone (WGS84 / UTM north), chosen from its centroid."""
import functools

import numpy as np
import shapely
from pyproj import Transformer


def utm_epsg(lon, lat):
    zone = int((lon + 180) // 6) + 1
    return (32600 if lat >= 0 else 32700) + zone


@functools.lru_cache(maxsize=64)
def tf(src, dst):
    return Transformer.from_crs(src, dst, always_xy=True)


def to_utm(epsg):
    return tf(4326, epsg).transform


def to_wgs(epsg):
    return tf(epsg, 4326).transform


def tile_of(x, y, S):
    return int(x // S), int(y // S)


def tile_box(tx, ty, S, pad=0.0):
    return (tx * S - pad, ty * S - pad, (tx + 1) * S + pad, (ty + 1) * S + pad)


def reproject_xy(xy, src, dst):
    t = tf(src, dst)
    x, y = t.transform(xy[:, 0], xy[:, 1])
    return np.column_stack([x, y])


def transform(func, geom):
    """Apply a coordinate function such as `tf(a, b).transform` to a shapely geometry.

    Same call as the old `transform(func, geom)` (deprecated in shapely 2.2), but vectorized: `func`
    gets coordinate arrays x, y and returns new arrays."""
    return shapely.transform(geom, lambda x, y: func(x, y), interleaved=False)
