"""Database schema, snapshot seeding, and re-seed idempotency tests."""

from app.db import ensure_seeded, get_db, seed_from_dataset
from app.models import Favorite, Station, StationEntrance
from app.services.transit_data import load_seed_snapshot


def test_seed_populates_full_mta_network(app):
    with app.app_context():
        db = get_db()
        stations = Station.get_all()
        assert len(stations) >= 480

        ada_count = sum(1 for s in stations if s["accessible"] >= 1)
        assert ada_count >= 150

        ent_count = db.execute("SELECT COUNT(*) AS c FROM station_entrances").fetchone()["c"]
        edge_count = db.execute("SELECT COUNT(*) AS c FROM track_edges").fetchone()["c"]
        tr_count = db.execute("SELECT COUNT(*) AS c FROM station_transfers").fetchone()["c"]
        assert ent_count >= 2000
        assert edge_count >= 1800
        assert tr_count >= 140

        # Times Sq-42 St (1/2/3) has real GTFS ID 127, complex 611, ADA=1, and entrances
        tsq = Station.get_by_gtfs_id("127")
        assert tsq is not None
        assert "Times Sq" in tsq["name"]
        assert tsq["accessible"] == 1
        assert len(StationEntrance.get_by_station(tsq["id"])) >= 1


def test_reseed_preserves_user_favorites(app):
    with app.app_context():
        tsq = Station.get_by_gtfs_id("127")
        assert tsq is not None
        Favorite.add("user_abc", station_id=tsq["id"])
        Favorite.add("user_abc", route_id="A")

        # ensure_seeded without force is a no-op
        assert ensure_seeded(force=False) is False

        # Full dataset re-seed preserves station primary key & favorites
        ds = load_seed_snapshot()
        assert ds is not None
        seed_from_dataset(ds)

        favs = Favorite.list_for_user("user_abc")
        assert len(favs) == 2
        station_fav = [f for f in favs if f["station_id"] is not None][0]
        assert station_fav["station_id"] == tsq["id"]
        assert station_fav["gtfs_stop_id"] == "127"
        assert "Times Sq" in station_fav["station_name"]
