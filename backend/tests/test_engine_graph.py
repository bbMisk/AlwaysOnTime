"""Pure unit tests for TransitGraph, GTFS shape slicing, Dijkstra routing, and corridor discovery."""

from __future__ import annotations

from app.engine.graph import TransitGraph
from app.engine.router import find_best_itinerary, generate_corridor_pool
from app.infrastructure.mta_static import load_seed_snapshot


def _build_full_graph() -> TransitGraph:
    ds = load_seed_snapshot()
    assert ds is not None
    # Assign deterministic IDs for pure graph tests
    stations = [st.model_copy(update={"id": idx + 1}) for idx, st in enumerate(ds.stations)]
    return TransitGraph(stations, ds.track_edges, ds.transfers, ds.track_shapes)


def test_graph_loads_real_nyc_network_and_curved_shapes() -> None:
    graph = _build_full_graph()
    assert len(graph.stations) >= 480
    assert len(graph.track_shapes) >= 35

    geojson = graph.network_shapes_geojson()
    assert geojson["type"] == "FeatureCollection"
    assert len(geojson["features"]) == len(graph.track_shapes)

    # Slicing along a curved lower Manhattan leg (14 St -> South Ferry on the 1 line) returns curved vertices
    curved_geom = graph.leg_geometry("1", ["132", "133", "134", "135", "136", "137", "138", "139", "140", "142"])
    assert len(curved_geom) >= 6
    # Straight Midtown 7th Ave segment still slices cleanly with exact pinned station endpoints
    straight_geom = graph.leg_geometry("1", ["127", "128", "129", "130", "131", "132"])
    assert len(straight_geom) >= 2
    assert straight_geom[0] != straight_geom[-1]


def test_direct_and_multi_leg_transfer_routing() -> None:
    graph = _build_full_graph()

    # NYU Tandon (Brooklyn) -> Columbia University (Uptown Manhattan)
    orig = graph.nearby_stations(40.6942, -73.9866, limit=10)
    dest = graph.nearby_stations(40.8075, -73.9626, limit=10)

    pool = generate_corridor_pool(
        graph, orig, dest, mild_penalties={}, safety_penalties={}, max_corridors=4
    )
    assert len(pool) >= 2
    for itin in pool:
        assert len(itin.segments) >= 1
        assert all(len(seg.stops) >= 2 for seg in itin.segments)


def test_ada_only_routing_excludes_non_accessible_stations() -> None:
    graph = _build_full_graph()
    orig = graph.nearby_stations(40.6942, -73.9866, accessible_only=True, limit=10)
    dest = graph.nearby_stations(40.7527, -73.9772, accessible_only=True, limit=10)

    itin = find_best_itinerary(graph, orig, dest, accessible_only=True)
    assert itin is not None
    assert itin.origin_station.accessible >= 1
    assert itin.dest_station.accessible >= 1
    for seg in itin.segments[1:]:
        assert graph.by_gtfs[seg.from_stop_id].accessible >= 1


def test_avoid_lines_produces_contingency_corridor() -> None:
    graph = _build_full_graph()
    orig = graph.nearby_stations(40.7145, -73.9570, limit=10)  # Williamsburg
    dest = graph.nearby_stations(40.7527, -73.9772, limit=10)  # Grand Central

    normal = find_best_itinerary(graph, orig, dest)
    assert normal is not None
    bypass = find_best_itinerary(graph, orig, dest, avoid_lines={"L"})
    assert bypass is not None
    assert "L" not in bypass.lines_used


def test_in_memory_entrances_and_complex_siblings() -> None:
    ds = load_seed_snapshot()
    assert ds is not None
    stations = [st.model_copy(update={"id": idx + 1}) for idx, st in enumerate(ds.stations)]
    id_by_gtfs = {st.gtfs_stop_id: st.id for st in stations}
    entrances = [
        ent.model_copy(update={"id": i + 1, "station_id": id_by_gtfs[ent.gtfs_stop_id]})
        for i, ent in enumerate(ds.entrances)
        if ent.gtfs_stop_id in id_by_gtfs
    ]
    graph = TransitGraph(stations, ds.track_edges, ds.transfers, ds.track_shapes, entrances=entrances)

    tsq = graph.by_gtfs["127"]
    nearest = graph.find_nearest_entrance(tsq.latitude, tsq.longitude, tsq.id, require_entry=True)
    assert nearest is not None
    assert nearest.station_id == tsq.id
    siblings = graph.get_complex_siblings(tsq.complex_id, exclude_station_id=tsq.id)
    assert len(siblings) >= 2
    assert all(s.id != tsq.id for s in siblings)
