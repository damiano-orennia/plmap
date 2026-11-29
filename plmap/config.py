"""Run configuration: one YAML file per state run. See config/example_PA.yaml for every option."""
import copy
import os

import yaml

DEFAULTS = {
    "state": None,                 # USPS code, e.g. "PA"
    "state_fips": None,            # e.g. "42"
    "counties": "all",             # "all", or a list of county names / 5-digit GEOIDs
    "workdir": "./work",           # all inputs, caches and outputs go under <workdir>/<state>/
    "tile_size_m": 600,
    "tile_selection": "all",       # "all" = every tile in the county; "populated" = tiles with a building or mapped line
    "limit_bbox_wgs84": None,      # [minlon, minlat, maxlon, maxlat] - restrict a run to a small area (testing)
    "workers": 0,                  # tile workers; 0 = number of CPU cores
    "wire_profile": "canopy",      # "canopy" (eastern / wooded states, validated in PA) or "arid" (validated in NV)
    "urban_rule": False,           # stricter thresholds in tiles with >= urban_min_buildings (used in NV)
    "urban_min_buildings": 60,
    "lidar": {
        "datasets": "auto",        # "auto" = pick from the USGS 3DEP EPT index, newest first; or an explicit priority list
        "min_year": 2010,
        "exclude": [],             # dataset names to skip
        "max_density": 12.0,       # thin tiles above this many points per m2 (speed; detection unaffected)
        "share_nodes": 2.0,        # cache octree nodes wider than this many tiles on disk (shared by neighbouring tiles; 0 = off)
        "min_tile_coverage": 0.3,  # share of a tile a dataset must cover to be used for it
        "local_laz": [],           # folders of downloaded LAZ files, used only where the EPT bucket has none: [{name: "PA_17County_D24", local_dir: /data/york_laz}]
        "planetary_computer": [],  # extra COPC surveys on Microsoft Planetary Computer, used only where the EPT bucket has none: [{match: "PA_LuzerneCounty_2018"}]
        "index_url": "https://raw.githubusercontent.com/hobuinc/usgs-lidar/master/boundaries/resources.geojson",
        "bucket_url": "https://s3-us-west-2.amazonaws.com/usgs-lidar-public/",
    },
    "thresholds": {                # corridor evidence tiers (see docs/APPROACH.md)
        "strong_cover": 0.2, "strong_contrast": 6.0, "min_hag": 5.0,
        "offroad_cover": 0.3,
        "urban_cover": 0.35, "urban_contrast": 10.0, "urban_offroad_cover": 0.45,
        "high_conductor_m": 14.0,
        "new_line_buffer_m": 15.0,   # lidar length within this distance of an OSM line is not "new"
        "dedupe_buffer_m": 6.0,
        # pole-chain tier (added in batch 6): road sides with tall returns at one steady offset in most 30 m bins.
        # Catches distribution lines where the survey returned poles and crossarms but few wire points.
        "pole_chain": {"enabled": True, "bin_m": 30.0, "cover": 0.6, "contrast": 4.0, "min_hag": 5.0, "max_hag": 16.0,
                       "min_run_m": 300.0, "join_m": 12.0, "shadow_m": 20.0},
    },
    "gapfill": {
        "enabled": True,
        "weak_cover": 0.05, "weak_contrast": 3.0, "weak_min_n": 0,   # PA values; NV used 0.1 / 4 / 6
        "single_span_max_m": 120, "component_max_m": 1000,
        "end_snap_max_m": 40, "pole_review": True,
    },
    "align": {                     # final step, run in `package` (plmap/align.py): one continuous feature per line
        "enabled": True,
        "bridge": True,            # road-corridor and straight-line bridges over longer gaps
        "pole_evidence": True,     # OSM poles (+ cached Mapillary poles) as evidence inside gaps; never a line on their own
    },
    "output": {"distribution_only": True,    # the deliverable: power_type 'distribution' / 'distribution (inferred)' only
               "clip_to_processed": True},   # cut lines at the edge of the processed counties; label county by location
    "network": {"enabled": True,             # snap line ends into a network; write node/edge CSVs (network.py)
                "touch_m": 5.0,              # snap an end onto a line this close, any direction
                "snap_m": 25.0, "max_turn_deg": 60.0,      # ... or this close and roughly ahead (a tap stopping short)
                "reach_m": 60.0, "reach_turn_deg": 30.0},  # standard onto standard: straight ahead up to this far
    "utility": {"enabled": True,             # utility name per line from HIFLD retail service territories (utility.py)
                "territories": None},        # GeoJSON path; default <workdir>/<STATE>/inputs/retail_territories.geojson
    "checks": {"min_tile_lidar_share": 0.9,  # county check (checks.py): share of county tiles with lidar
               "min_ratio": 0.4,             # standard km/km2 and building coverage vs neighbours' median
               "acknowledged": {}},          # county -> note: known weak counties that may ship with a README note
    "frontier": {"enabled": True, "max_rounds": 5, "min_new_tiles": 10},
    "mapillary": {"enabled": True, "token_env": "MAPILLARY_TOKEN"},
    "overture": {"release": "2026-10-21.0",
                 "bucket_url": "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/"},
    "buildings": {"source": "ms-planetary-computer", "release": "2023-04-25"},
    # Build on an earlier release when the per-county work files of its counties are gone (or were made elsewhere):
    # its final features, summary rows and county-check rows stand in for those counties (package.base_counties).
    # A county with its own lines_final.pkl always wins. See docs/RUNBOOK.md section 6b.
    "base": {"geojson": None,      # <STATE>_power_lines.geojson of the earlier release
             "summary": None,      # <STATE>_summary_by_county.csv of the same release
             "checks": None},      # <STATE>_county_checks.csv of the same release (lidar tile share, built-up cells)
    "extra_lines": [],             # optional [{path: lines.geojson, source: "Vendor X"}] scored against lidar and used as support
    "qa": {"naip_year": None},     # None = latest NAIP available
}


def _merge(a, b):
    out = copy.deepcopy(a)
    for k, v in (b or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


class Config(dict):
    __getattr__ = dict.__getitem__

    @property
    def root(self):
        return os.path.join(os.path.abspath(self["workdir"]), self["state"])

    def path(self, *parts):
        p = os.path.join(self.root, *parts)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        return p

    def cdir(self, county, *parts):
        """Per-county working path."""
        return self.path("counties", county, *parts)


def _read(path, seen=()):
    """YAML settings of `path`; `extends: other.yaml` (relative to this file) merges this file over another one."""
    path = os.path.abspath(path)
    if path in seen:
        raise ValueError(f"config extends itself: {path}")
    with open(path) as f:
        user = yaml.safe_load(f) or {}
    parent = user.pop("extends", None)
    if parent:
        return _merge(_read(os.path.join(os.path.dirname(path), parent), (*seen, path)), user)
    return user


def load(path):
    cfg = Config(_merge(DEFAULTS, _read(path)))
    if not cfg["state"] or not cfg["state_fips"]:
        raise ValueError("config needs state and state_fips")
    cfg["state_fips"] = str(cfg["state_fips"]).zfill(2)
    return cfg
