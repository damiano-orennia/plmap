"""Offline unit tests on a synthetic point cloud: a wire span beside a road, a tree and a house roof."""
import json
import os
import tempfile

import numpy as np
import pandas as pd
from shapely.geometry import LineString

from plmap.evidence import Evidence
from plmap.geo import utm_epsg
from plmap.plan import survey_year
from plmap.wires import extract, hag, wire_points


def synthetic(seed=0):
    rng = np.random.default_rng(seed)
    gx, gy = np.meshgrid(np.arange(0, 200, 0.5), np.arange(0, 200, 0.5))
    ground = np.column_stack([gx.ravel(), gy.ravel(), 100 + 0.01 * gx.ravel()])
    # wire: y = 50, 8 m above ground, two conductors 0.6 m apart, a return every ~1.5 m on each
    # (typical of 3DEP QL2 surveys at 2-8 pts/m2: wires return far fewer points than surfaces)
    xs = np.arange(10, 190, 1.5)
    wire = np.vstack([np.column_stack([xs + rng.normal(0, .2, len(xs)), np.full(len(xs), 50 + dy), 108 + 0.01 * xs]) for dy in (-0.3, 0.3)])
    # tree: dense canopy 3-12 m tall, radius 5 m, at (100, 120)
    n = 6000; r = 5 * np.sqrt(rng.random(n)); a = rng.random(n) * 2 * np.pi
    tree = np.column_stack([100 + r * np.cos(a), 120 + r * np.sin(a), 103 + 9 * rng.random(n)])
    # roof: flat 6 m high, 10 x 10 m at (150, 150)
    rx, ry = np.meshgrid(np.arange(145, 155, 0.5), np.arange(145, 155, 0.5))
    roof = np.column_stack([rx.ravel(), ry.ravel(), np.full(rx.size, 106 + 1.5)])
    P = np.vstack([ground, wire, tree, roof])
    c = np.r_[np.full(len(ground), 2), np.full(len(wire) + len(tree) + len(roof), 1)]
    return dict(x=P[:, 0], y=P[:, 1], z=P[:, 2], c=c), len(ground), len(wire)


def test_hag():
    p, ng, nw = synthetic()
    h = hag(p)
    assert np.allclose(np.median(h[ng:ng + nw]), 8, atol=0.5)


def test_wire_points_reject_tree_keep_wire():
    p, ng, nw = synthetic()
    X, H, lin = wire_points(p, hag(p), "canopy")
    near_wire = np.abs(X[:, 1] - 50) < 2
    assert near_wire.sum() > 0.6 * nw
    in_tree = np.hypot(X[:, 0] - 100, X[:, 1] - 120) < 5
    assert in_tree.sum() < 0.05 * near_wire.sum()


def test_extract_finds_the_span():
    p, _, _ = synthetic()
    lines, _ = extract(p, "canopy")
    assert any(abs(np.mean([c[1] for c in ln["coords"]]) - 50) < 2 and np.hypot(*np.subtract(*ln["coords"])) > 100 for ln in lines)


def test_evidence_scores_road_side():
    p, _, _ = synthetic()
    X, H, lin = wire_points(p, hag(p), "canopy")
    with tempfile.TemporaryDirectory() as d:
        np.savez(os.path.join(d, "0_0.npz"), xyz=X, h=H.astype(np.float32), lin=lin.astype(np.float32))
        E = Evidence(d, 600)
        road = LineString([(20, 42), (180, 42)])           # road 8 m south of the wire
        sc = E.score(road, lo=1.5, hi=25)                   # left side of an eastbound road = north
        assert sc["cover"] > 0.5 and sc["contrast"] > 6 and abs(sc["offset"] - 8) < 1.5 and sc["hag"] > 5
        other = E.score(road, lo=-25, hi=-1.5)
        assert other["cover"] < 0.1


def test_helpers():
    assert survey_year("PA_WesternPA_1_2019") == 2019
    assert survey_year("NV_ClarkCo_1_B22") == 2022
    assert utm_epsg(-79.9, 40.4) == 32617 and utm_epsg(-119.8, 39.5) == 32611


def test_extract_arid_profile():
    p, _, _ = synthetic(1)
    lines, _ = extract(p, "arid")
    assert any(abs(np.mean([c[1] for c in ln["coords"]]) - 50) < 2 for ln in lines)


def test_align_staggered_pieces_become_one_line():
    from shapely.geometry import LineString

    from plmap import align
    road = [dict(geom=LineString([(0, 0), (500, 0)]), mtfcc="S1400", name="Test Rd")]
    items = []
    for k, off in enumerate([8, 11, 7, 10, 9]):      # five 90 m pieces, staggered 7-11 m north of the road
        x0 = k * 100
        items.append(dict(role="lidar", standard=True, geom=LineString([(x0 + 5, off), (x0 + 95, off)]),
                          props=dict(lidar_kind="road_side", gap_fill=0, wire_height_m=8.0, lidar_wire_cover=0.5, lidar_contrast=20.0)))
    out, st = align.align(items, road)
    lines = [it for it in out if it["role"] != "osm"]
    assert len(lines) == 1 and lines[0]["props"]["merged_parts"] == 5
    g = lines[0]["geom"]
    assert g.geom_type == "LineString" and abs(g.length - 490) < 5
    ys = [c[1] for c in g.coords]
    assert max(ys) - min(ys) < 0.5 and 8 <= ys[0] <= 10       # one straight line at the median offset


def test_align_leaves_other_side_separate():
    from shapely.geometry import LineString

    from plmap import align
    road = [dict(geom=LineString([(0, 0), (300, 0)]), mtfcc="S1400", name="Test Rd")]
    mk = lambda x0, x1, y: dict(role="lidar", standard=True, geom=LineString([(x0, y), (x1, y)]), props=dict(lidar_kind="road_side", gap_fill=0))
    items = [mk(0, 140, 9), mk(150, 290, 10), mk(0, 140, -9), mk(150, 290, -10)]
    out, st = align.align(items, road)
    assert len([it for it in out if it["role"] != "osm"]) == 2


def test_offroad_dashes_join_and_osm_duplicates_drop():
    from shapely.geometry import LineString

    from plmap import align
    lid = lambda a, b: dict(role="lidar", standard=True, geom=LineString([a, b]), props=dict(lidar_kind="off_road", gap_fill=0))
    items = [lid((0, 1000), (100, 1100)), lid((140, 1140), (240, 1240)), lid((280, 1280), (380, 1380)),   # one dashed corridor line
             dict(role="osm", standard=True, geom=LineString([(1000, 0), (1000, 800)]), props=dict(osm_power="line")),
             lid((1015, 100), (1015, 400))]                                                             # runs 15 m beside a mapped transmission line
    out, st = align.align(items, [dict(geom=LineString([(5000, 5000), (5100, 5000)]), mtfcc="S1400", name="Far Rd")])
    lids = [it for it in out if it["role"] == "lidar"]
    assert st["osm_dup_features_removed"] == 1
    assert len(lids) == 1 and lids[0]["props"]["merged_parts"] == 3


def test_osm_shadow_keeps_line_across_road():
    from shapely.geometry import LineString

    from plmap import align
    osm = dict(role="osm", standard=True, anchor=True, geom=LineString([(0, -15), (500, -15)]), props={"osm_power": "line"})
    near = dict(role="lidar", standard=True, geom=LineString([(0, -20), (500, -20)]), props={})
    across = dict(role="lidar", standard=True, geom=LineString([(0, 15), (500, 15)]), props={})
    road = [LineString([(-50, 0), (550, 0)])]
    out, st = align.osm_shadow([osm, near, across], tx_m=40, roads=road)
    ys = sorted(round(it["geom"].coords[0][1]) for it in out if it["role"] == "lidar")
    assert ys == [15]


def test_short_line_beside_long_osm_dropped_even_across_road():
    from shapely.geometry import LineString

    from plmap import align
    osm = dict(role="osm", standard=True, anchor=True, geom=LineString([(0, -15), (1000, -15)]), props={"osm_power": "line"})
    short = dict(role="lidar", standard=True, geom=LineString([(100, 15), (200, 15)]), props={})
    long_ = dict(role="lidar", standard=True, geom=LineString([(300, 15), (900, 15)]), props={})
    out, n = align.short_beside_osm([osm, short, long_])
    assert n == 1 and sum(it["role"] == "lidar" for it in out) == 1


def test_parallel_offroad_circuits_become_one_line():
    from shapely.geometry import LineString

    from plmap import align
    mk = lambda y, x0, x1: dict(role="lidar", standard=True, geom=LineString([(x0, y), (x1, y)]), props={"lidar_kind": "off_road", "gap_fill": 0})
    items = [mk(0, 0, 400), mk(12, 0, 250), mk(12, 330, 400)]
    out, n = align._offroad_corridors(items)
    assert n == 1 and len(out) == 1
    g = out[0]["geom"]
    assert abs(g.length - 400) < 25 and all(-2 < y < 14 for _, y in g.coords)


def _lid(x0, x1, y, std=False):
    return dict(role="lidar", standard=std, geom=LineString([(x0, y), (x1, y)]),
                props={"county": "t", "source": "Lidar", "confidence": "standard" if std else "low_review", "gap_fill": 0})


def test_road_bridge_fills_long_gap_along_road():
    from plmap import align
    road = [dict(name="Main Rd", geom=LineString([(-100, 0), (2000, 0)]))]
    items = [_lid(0, 300, 8), _lid(600, 900, 8)]          # 300 m gap, same side, same offset
    out, st = align.road_bridge(items, road)
    br = [i for i in out if i["props"].get("gap_fill_class") == "road_bridge"]
    assert st["bridges"] == 1 and abs(br[0]["geom"].length - 300) < 5
    # opposite side ends: no bridge
    out, st = align.road_bridge([_lid(0, 300, 8), _lid(600, 900, -8)], road)
    assert st.get("bridges", 0) == 0


def test_merge_simple_chains_only_where_nothing_else_touches():
    from plmap import align
    a, b, c = _lid(0, 100, 0, True), _lid(100, 200, 0, True), _lid(205, 300, 0, False)   # 5 m gap a-b-c in line
    out, n, p = align.merge_simple_chains([a, b, c])
    assert n == 1 and len(out) == 1 and abs(out[0]["geom"].length - 300) < 1 and out[0]["props"]["confidence"] == "standard"
    spur = dict(role="lidar", standard=True, geom=LineString([(100, 0), (100, 80)]), props={"confidence": "standard"})
    out, n, p = align.merge_simple_chains([a, b, spur])        # a T junction at x=100: keep the break
    assert n == 0 and len(out) == 3


def test_side_switch_keeps_one_line_and_crosses():
    from plmap import align
    road = [dict(name="Main Rd", geom=LineString([(-100, 0), (2000, 0)]))]
    west = _lid(0, 600, 8, True)             # north side, runs to x=600
    east = _lid(450, 1200, -8, True)         # south side from x=450: 150 m side by side
    ev = [west, east, _lid(450, 600, -8, True)]   # extra lidar on the south side inside the overlap
    out, st = align.resolve_side_overlaps([west, east], road, ev)
    assert st["side_switches"] == 1
    w = [i for i in out if i["geom"].coords[0][1] == 8][0]
    assert max(x for x, _ in w["geom"].coords) <= 452      # north line cut back to the overlap start
    assert any(i["props"].get("gap_fill_class") == "side_switch" for i in out)



def test_transmission_is_context_only_and_corridor_dashes_join():
    from plmap import align
    tx = dict(role="osm", standard=True, geom=LineString([(0, 30), (3000, 30)]), props={"osm_power": "line", "power_type": "transmission"})
    dashes = [_lid(x, x + 150, 500, True) for x in (0, 450, 900, 1350)]     # off-road, 300 m gaps, collinear
    out, st = align.align([tx] + dashes, [dict(geom=LineString([(9000, 9000), (9100, 9000)]), mtfcc="S1400", name="Far Rd")])
    assert st["corridor_bridges"] == 3 and st["context_only_lines"] == 1
    lines = [i for i in out if i["role"] != "osm"]
    assert len(lines) == 1 and abs(lines[0]["geom"].length - 1500) < 2
    assert any(i["role"] == "osm" for i in out)                              # transmission comes back unchanged


def test_poles_let_a_long_road_gap_bridge():
    import numpy as np

    from plmap import align
    road = [dict(name="Main Rd", geom=LineString([(-100, 0), (4000, 0)]))]
    items = [_lid(0, 400, 8, True), _lid(1300, 1700, 8, False)]            # 900 m gap: too long without evidence
    out, st = align.road_bridge(items, road)
    assert st.get("bridges", 0) == 0
    poles = np.array([[x, 10.0] for x in range(450, 1300, 120)])         # a pole every 120 m along the gap
    out, st = align.road_bridge(items, road, poles=align._pole_tree(poles))
    br = [i for i in out if i["props"].get("gap_fill_class") == "road_bridge"]
    assert st["bridges"] == 1 and st["bridges_pole_supported"] == 1 and br[0]["standard"]
    assert "poles along the gap" in br[0]["props"]["gap_evidence"]


def test_pole_filter_drops_highway_and_median_poles():
    import numpy as np

    from plmap import align
    road = [dict(name="Elm St", mtfcc="S1400", geom=LineString([(0, 0), (3000, 0)])),
            dict(name="I-80", mtfcc="S1100", geom=LineString([(0, 500), (3000, 500)]))]
    poles = np.array([[100, 9.0],      # beside a local street: kept
                      [200, 1.0],      # on the street centreline (median lighting): dropped
                      [300, 520.0],    # 20 m from the interstate (highway lighting): dropped
                      [900, 9000.0]])  # far outside the roads' extent: dropped
    kept = align._filter_poles(poles, road)
    assert kept.tolist() == [[100.0, 9.0]]


def test_is_distribution_filter():
    from plmap.package import is_distribution
    assert is_distribution({"power_type": "distribution", "osm_power": "minor_line"})
    assert is_distribution({"power_type": "distribution (inferred)"})
    assert not is_distribution({"power_type": "transmission", "osm_power": "line"})
    assert not is_distribution({"power_type": "distribution", "osm_power": "line"})      # mapped transmission, whatever the label
    assert not is_distribution({"power_type": "unknown (high conductors)"})


def test_fit_signed_offset_and_station_range():
    import shapely

    from plmap import align
    road = [dict(name="Main Rd", geom=LineString([(0, 0), (1000, 0)]))]
    axes = align._axes(road); tree = shapely.STRtree(axes)
    left = align._fit(LineString([(100, 8), (300, 8)]), axes, tree)     # 8 m left of an eastbound road
    right = align._fit(LineString([(100, -8), (300, -8)]), axes, tree)
    assert left[0] == 0 and abs(left[1] - 100) < 1e-6 and abs(left[2] - 300) < 1e-6 and abs(left[3] - 8) < 1e-6
    assert abs(right[3] + 8) < 1e-6
    assert align._fit(LineString([(500, 5), (500, 200)]), axes, tree) is None   # crosses the road: no fit


def test_every_module_imports():
    """Catches missing system libraries in a container (e.g. rasterio needs libexpat1)."""
    import importlib
    import pkgutil

    import plmap
    for m in pkgutil.iter_modules(plmap.__path__):
        if m.name != "__main__":                    # __main__ runs the command line
            importlib.import_module(f"plmap.{m.name}")


# ---------- state-level steps (network.py, package ids) ----------
def _feat(coords_albers, lid, county="a", conf="standard"):
    """GeoJSON-like feature from EPSG:5070 coordinates (one part)."""
    from shapely.geometry import MultiLineString, mapping

    from plmap.geo import tf, transform
    g = transform(tf(5070, 4326).transform, MultiLineString([coords_albers]))
    return {"type": "Feature", "properties": {"line_id": lid, "county": county, "confidence": conf}, "geometry": mapping(g)}


X0, Y0 = 1500000.0, 2100000.0


def test_network_snaps_a_tap_onto_the_main_line_and_splits_it():
    from plmap import network
    main = _feat([(X0, Y0), (X0 + 1000, Y0)], "M")
    tap = _feat([(X0 + 500, Y0 + 300), (X0 + 500, Y0 + 20)], "T")          # stops 20 m short, pointing at the main line
    far = _feat([(X0 + 2000, Y0 + 500), (X0 + 2100, Y0 + 500)], "F")      # nothing near: stays apart
    F, nodes, edges, st = network.build([main, tap, far])
    assert st["snapped"] == 1
    assert F[0]["properties"]["network_id"] == F[1]["properties"]["network_id"] != F[2]["properties"]["network_id"]
    assert sum(e["feature"] == 0 for e in edges) == 2                    # main line split at the junction
    assert max(n["degree"] for n in nodes) == 3
    assert abs(F[0]["properties"]["network_km"] - 1.30) < 0.01


def test_network_does_not_snap_sideways_beyond_touch_distance():
    from plmap import network
    a = _feat([(X0, Y0), (X0 + 500, Y0)], "A")
    b = _feat([(X0 + 400, Y0 + 15), (X0 + 900, Y0 + 15)], "B")            # parallel, 15 m apart, overlapping
    F, nodes, edges, st = network.build([a, b])
    assert st["snapped"] == 0 and F[0]["properties"]["network_id"] != F[1]["properties"]["network_id"]


def test_clip_to_counties_cuts_at_the_processed_edge_and_relabels():
    from shapely.geometry import box

    from plmap import network
    from plmap.geo import tf, transform
    W = tf(5070, 4326).transform
    ctys = [dict(key="a", geom=transform(W, box(X0, Y0, X0 + 1000, Y0 + 1000))),
            dict(key="b", geom=transform(W, box(X0 + 1000, Y0, X0 + 2000, Y0 + 1000)))]
    across = _feat([(X0 + 900, Y0 + 500), (X0 + 1800, Y0 + 500)], "X", county="a")    # mostly in b
    outside = _feat([(X0 + 1500, Y0 + 900), (X0 + 1500, Y0 + 1600)], "O", county="b")  # leaves the processed area
    gone = _feat([(X0 + 500, Y0 + 1200), (X0 + 600, Y0 + 1300)], "G", county="a")
    F, st = network.clip_to_counties([across, outside, gone], ctys)
    assert [f["properties"]["line_id"] for f in F] == ["X", "O"]
    assert F[0]["properties"]["county"] == "b" and st["relabelled"] == 1 and st["outside_dropped"] == 1
    from shapely.geometry import shape
    g = transform(tf(4326, 5070).transform, shape(F[1]["geometry"]))
    assert abs(g.length - 100) < 1


def test_ids_unique_and_checked():
    import pytest

    from plmap import package
    fs = [dict(props={"line_id": "A-LID-1"}), dict(props={"line_id": "A-LID-1"}), dict(props={"line_id": "A-LID-2"})]
    package._unique_ids(fs)
    assert [f["props"]["line_id"] for f in fs] == ["A-LID-1", "A-LID-1-2", "A-LID-2"]
    package.validate_ids([{"properties": {"line_id": "x"}}, {"properties": {"line_id": "y"}}])
    with pytest.raises(ValueError):
        package.validate_ids([{"properties": {"line_id": None}}])


def test_flight_year():
    from plmap.package import flight_year
    assert flight_year("USGS_LPC_PA_Dauphin_2016_LAS_2017") == 2016
    assert flight_year("PA_17County_D24") == 2024
    assert flight_year("PA_WesternPA_2_2019") == 2019


def test_utility_rule_skips_county_placeholder_municipals():
    import json
    import tempfile

    from shapely.geometry import box, mapping

    from plmap import utility
    from plmap.geo import tf, transform
    W = tf(5070, 4326).transform
    Z = [("BIG IOU", "INVESTOR OWNED", box(X0 - 50000, Y0 - 50000, X0 + 50000, Y0 + 50000)),
         ("BOROUGH AS COUNTY", "MUNICIPAL", box(X0 - 20000, Y0 - 20000, X0 + 20000, Y0 + 20000)),   # 1,600 km2 placeholder
         ("REAL TOWN", "MUNICIPAL", box(X0 + 2000, Y0 - 2000, X0 + 6000, Y0 + 2000)),               # 16 km2
         ("A COOP", "COOPERATIVE", box(X0 - 30000, Y0 - 30000, X0 + 30000, Y0 + 30000))]
    fc = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"name": n, "type": t},
                                                     "geometry": mapping(transform(W, g))} for n, t, g in Z]}
    fn = tempfile.mktemp(suffix=".geojson"); json.dump(fc, open(fn, "w"))
    F = [_feat([(X0 - 1000, Y0), (X0 + 1000, Y0)], "A"), _feat([(X0 + 3000, Y0), (X0 + 4000, Y0)], "B")]
    utility.assign(F, fn)
    assert F[0]["properties"]["utility"] == "BIG IOU" and F[0]["properties"]["utility_overlap"] == "A COOP"
    assert F[1]["properties"]["utility"] == "REAL TOWN"


def _base_cfg(tmp_path):
    """A config whose base release holds two counties ('a': 2 lines, 'b': 1 line) and no per-county work files."""
    from plmap import config
    F = [{"type": "Feature", "properties": {"line_id": f"A-{i}", "county": "a", "confidence": "standard"},
          "geometry": {"type": "MultiLineString", "coordinates": [[[-77.0 + i / 100, 40.0], [-77.0 + i / 100, 40.01]]]}} for i in range(2)]
    F.append({"type": "Feature", "properties": {"line_id": "B-0", "county": "b", "confidence": "low_review"},
              "geometry": {"type": "MultiLineString", "coordinates": [[[-76.0, 40.0], [-76.0, 40.01]]]}})
    (tmp_path / "base.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": F}))
    pd.DataFrame([dict(county="a", lidar_km=1.0, buildings=10, bldg_within100m_with_fills=0.5, lidar_surveys="X", fill_pole_km=0.1,
                       features=2, dangling_end_share=0.3),
                  dict(county="b", lidar_km=2.0, buildings=5, bldg_within100m_with_fills=0.2, lidar_surveys="Y", fill_pole_km=0.0,
                       features=1, dangling_end_share=0.4)]).to_csv(tmp_path / "summary.csv", index=False)
    (tmp_path / "c.yaml").write_text(f"state: PA\nstate_fips: '42'\nworkdir: {tmp_path}/work\n"
                                     f"base: {{geojson: {tmp_path}/base.geojson, summary: {tmp_path}/summary.csv}}\n")
    return config.load(str(tmp_path / "c.yaml"))


def test_base_release_stands_in_for_counties_without_work_files(tmp_path):
    from plmap import package
    cfg = _base_cfg(tmp_path)
    B = package.base_counties(cfg)
    assert sorted(B) == ["a", "b"]
    feats, summ = B["a"]
    assert [f["props"]["line_id"] for f in feats] == ["A-0", "A-1"]
    assert feats[0]["geom"]["type"] == "MultiLineString"
    # only the per-county columns that county_features() makes are kept; packaging recomputes the rest
    assert summ["lidar_km"] == 1.0 and summ["fill_pole_km"] == 0.1 and "features" not in summ and "dangling_end_share" not in summ
    assert package.is_finished(cfg, "a") and not package.is_finished(cfg, "c")


def test_no_base_configured_means_no_base_counties(tmp_path):
    from plmap import config, package
    (tmp_path / "c.yaml").write_text(f"state: PA\nstate_fips: '42'\nworkdir: {tmp_path}/work\n")
    cfg = config.load(str(tmp_path / "c.yaml"))
    assert package.base_counties(cfg) == {} and not package.is_finished(cfg, "a")


def test_config_extends_merges_over_the_parent(tmp_path):
    from plmap import config
    (tmp_path / "p.yaml").write_text("state: PA\nstate_fips: 42\nchecks: {acknowledged: {erie: note}}\nworkers: 3\n")
    (tmp_path / "c.yaml").write_text("extends: p.yaml\nworkers: 1\nbase: {geojson: x.geojson}\n")
    cfg = config.load(str(tmp_path / "c.yaml"))
    assert cfg.workers == 1 and cfg.state_fips == "42" and cfg.checks["acknowledged"] == {"erie": "note"}
    assert cfg.base["geojson"] == "x.geojson" and cfg.base["summary"] is None and "extends" not in cfg


def test_network_keeps_base_release_lines_as_delivered_but_joins_new_ones():
    from plmap import network
    main = _feat([(X0, Y0), (X0 + 1000, Y0)], "M")
    touch = _feat([(X0 + 200, Y0 + 300), (X0 + 200, Y0)], "T")            # base line already ending on the main line
    short = _feat([(X0 + 500, Y0 + 300), (X0 + 500, Y0 + 20)], "S")       # base line stopping 20 m short of it
    new = _feat([(X0 + 800, Y0 + 300), (X0 + 800, Y0 + 20)], "N")         # a new county's line stopping 20 m short
    end0 = list(short["geometry"]["coordinates"][0][-1]); n0 = len(new["geometry"]["coordinates"][0])
    F, nodes, edges, st = network.build([main, touch, short, new], frozen=frozenset({"M", "T", "S"}))
    ids = [f["properties"]["network_id"] for f in F]
    assert st["snapped"] == 1 and st["touching"] == 1                    # only the new line is snapped
    assert ids[0] == ids[1] == ids[3] != ids[2]                          # touching base line still joins the network
    assert list(F[2]["geometry"]["coordinates"][0][-1]) == end0                        # base end not moved
    assert len(F[3]["geometry"]["coordinates"][0]) == n0 + 1                          # new line gained the snap vertex
