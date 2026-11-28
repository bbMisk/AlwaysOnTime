"""SQLite repository layer with schema v3, WAL mode, and favorite-preserving upserts."""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.domain.transit import (
    Station,
    StationEntrance,
    TrackEdge,
    TrackShape,
    TransferConnection,
    TransitDataset,
)
from app.domain.user import CommuteCreateRequest, FavoriteItem, SavedCommute

logger = logging.getLogger(__name__)
SCHEMA_VERSION = "3"


class TransitRepository:
    """Explicit SQLite repository — zero global state, safe across tests and workers."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        if str(db_path) != ":memory:":
            db_path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 15000")
        conn.execute("PRAGMA foreign_keys = ON")
        if str(self.db_path) != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL")
        try:
            yield conn
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS stations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    gtfs_stop_id TEXT UNIQUE NOT NULL,
                    complex_id TEXT,
                    name TEXT NOT NULL,
                    borough TEXT DEFAULT '',
                    branch_line TEXT DEFAULT '',
                    latitude REAL NOT NULL,
                    longitude REAL NOT NULL,
                    lines TEXT DEFAULT '',
                    accessible INTEGER DEFAULT 0,
                    ada_notes TEXT DEFAULT '',
                    north_label TEXT DEFAULT 'Uptown',
                    south_label TEXT DEFAULT 'Downtown'
                );
                CREATE INDEX IF NOT EXISTS idx_stations_gtfs ON stations(gtfs_stop_id);
                CREATE INDEX IF NOT EXISTS idx_stations_complex ON stations(complex_id);

                CREATE TABLE IF NOT EXISTS station_entrances (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    station_id INTEGER NOT NULL REFERENCES stations(id) ON DELETE CASCADE,
                    gtfs_stop_id TEXT NOT NULL,
                    latitude REAL NOT NULL,
                    longitude REAL NOT NULL,
                    description TEXT DEFAULT 'Entrance',
                    entrance_type TEXT DEFAULT 'Stair',
                    accessible INTEGER DEFAULT 0,
                    entry_allowed INTEGER DEFAULT 1,
                    exit_allowed INTEGER DEFAULT 1
                );
                CREATE INDEX IF NOT EXISTS idx_entrances_station ON station_entrances(station_id);

                CREATE TABLE IF NOT EXISTS track_edges (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    line_id TEXT NOT NULL,
                    from_stop_id TEXT NOT NULL,
                    to_stop_id TEXT NOT NULL,
                    travel_seconds INTEGER NOT NULL,
                    daytime INTEGER DEFAULT 1,
                    UNIQUE(line_id, from_stop_id, to_stop_id)
                );

                CREATE TABLE IF NOT EXISTS station_transfers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    from_stop_id TEXT NOT NULL,
                    to_stop_id TEXT NOT NULL,
                    min_transfer_time INTEGER NOT NULL DEFAULT 180,
                    UNIQUE(from_stop_id, to_stop_id)
                );

                CREATE TABLE IF NOT EXISTS routes_meta (
                    route_id TEXT PRIMARY KEY,
                    short_name TEXT NOT NULL,
                    long_name TEXT DEFAULT '',
                    color TEXT NOT NULL DEFAULT '#808183',
                    text_color TEXT NOT NULL DEFAULT '#FFFFFF',
                    sort_order INTEGER DEFAULT 999
                );

                CREATE TABLE IF NOT EXISTS track_shapes (
                    shape_id TEXT PRIMARY KEY,
                    line_id TEXT NOT NULL,
                    color TEXT NOT NULL,
                    coordinates_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS favorites (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    station_id INTEGER REFERENCES stations(id) ON DELETE CASCADE,
                    gtfs_stop_id TEXT,
                    route_id TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS idx_favorites_user ON favorites(user_id);

                CREATE TABLE IF NOT EXISTS saved_commutes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    origin_label TEXT NOT NULL,
                    origin_lat REAL NOT NULL,
                    origin_lon REAL NOT NULL,
                    dest_label TEXT NOT NULL,
                    dest_lat REAL NOT NULL,
                    dest_lon REAL NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'arrive_by',
                    arrive_by TEXT NOT NULL DEFAULT '09:00',
                    buffer_profile TEXT NOT NULL DEFAULT 'zero_risk',
                    accessible_only INTEGER NOT NULL DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS idx_commutes_user ON saved_commutes(user_id);
                """
            )
            conn.execute(
                "INSERT OR REPLACE INTO metadata (key, value) VALUES ('schema_version', ?)",
                (SCHEMA_VERSION,),
            )
            conn.commit()

    def is_seeded(self) -> bool:
        with self._connect() as conn:
            st_cnt = int(conn.execute("SELECT COUNT(*) FROM stations").fetchone()[0])
            edge_cnt = int(conn.execute("SELECT COUNT(*) FROM track_edges").fetchone()[0])
            shp_cnt = int(conn.execute("SELECT COUNT(*) FROM track_shapes").fetchone()[0])
            return st_cnt > 0 and edge_cnt > 0 and shp_cnt > 0

    def seed_dataset(self, dataset: TransitDataset) -> dict[str, int]:
        with self._connect() as conn:
            for st in dataset.stations:
                conn.execute(
                    """
                    INSERT INTO stations (
                        gtfs_stop_id, complex_id, name, borough, branch_line,
                        latitude, longitude, lines, accessible, ada_notes,
                        north_label, south_label
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(gtfs_stop_id) DO UPDATE SET
                        complex_id = excluded.complex_id,
                        name = excluded.name,
                        borough = excluded.borough,
                        branch_line = excluded.branch_line,
                        latitude = excluded.latitude,
                        longitude = excluded.longitude,
                        lines = excluded.lines,
                        accessible = excluded.accessible,
                        ada_notes = excluded.ada_notes,
                        north_label = excluded.north_label,
                        south_label = excluded.south_label
                    """,
                    (
                        st.gtfs_stop_id,
                        st.complex_id,
                        st.name,
                        st.borough,
                        st.branch_line,
                        st.latitude,
                        st.longitude,
                        ",".join(st.lines),
                        st.accessible,
                        st.ada_notes,
                        st.north_label,
                        st.south_label,
                    ),
                )

            stop_to_id = {
                row["gtfs_stop_id"]: int(row["id"])
                for row in conn.execute("SELECT id, gtfs_stop_id FROM stations").fetchall()
            }

            conn.execute(
                """
                UPDATE favorites
                SET station_id = (SELECT id FROM stations WHERE stations.gtfs_stop_id = favorites.gtfs_stop_id)
                WHERE gtfs_stop_id IS NOT NULL
                """
            )

            conn.execute("DELETE FROM station_entrances")
            ent_rows = [
                (
                    stop_to_id[ent.gtfs_stop_id],
                    ent.gtfs_stop_id,
                    ent.latitude,
                    ent.longitude,
                    ent.description,
                    ent.entrance_type,
                    1 if ent.accessible else 0,
                    1 if ent.entry_allowed else 0,
                    1 if ent.exit_allowed else 0,
                )
                for ent in dataset.entrances
                if ent.gtfs_stop_id in stop_to_id
            ]
            conn.executemany(
                """
                INSERT INTO station_entrances (
                    station_id, gtfs_stop_id, latitude, longitude,
                    description, entrance_type, accessible, entry_allowed, exit_allowed
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ent_rows,
            )

            conn.execute("DELETE FROM track_edges")
            conn.executemany(
                """
                INSERT OR REPLACE INTO track_edges (line_id, from_stop_id, to_stop_id, travel_seconds, daytime)
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (e.line_id, e.from_stop_id, e.to_stop_id, e.travel_seconds, 1 if e.daytime else 0)
                    for e in dataset.track_edges
                ],
            )

            conn.execute("DELETE FROM station_transfers")
            conn.executemany(
                """
                INSERT OR REPLACE INTO station_transfers (from_stop_id, to_stop_id, min_transfer_time)
                VALUES (?, ?, ?)
                """,
                [(t.from_stop_id, t.to_stop_id, t.min_transfer_time) for t in dataset.transfers],
            )

            conn.execute("DELETE FROM routes_meta")
            conn.executemany(
                """
                INSERT OR REPLACE INTO routes_meta (route_id, short_name, long_name, color, text_color, sort_order)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (r.route_id, r.short_name, r.long_name, r.color, r.text_color, r.sort_order)
                    for r in dataset.routes
                ],
            )

            conn.execute("DELETE FROM track_shapes")
            conn.executemany(
                """
                INSERT OR REPLACE INTO track_shapes (shape_id, line_id, color, coordinates_json)
                VALUES (?, ?, ?, ?)
                """,
                [
                    (s.shape_id, s.line_id, s.color, json.dumps(s.coordinates, separators=(",", ":")))
                    for s in dataset.track_shapes
                ],
            )

            conn.execute(
                "INSERT OR REPLACE INTO metadata (key, value) VALUES ('data_generated_at', ?)",
                (dataset.generated_at,),
            )
            conn.commit()

        return {
            "stations": len(dataset.stations),
            "entrances": len(ent_rows),
            "track_edges": len(dataset.track_edges),
            "transfers": len(dataset.transfers),
            "track_shapes": len(dataset.track_shapes),
        }

    @staticmethod
    def _row_to_station(row: sqlite3.Row) -> Station:
        raw_lines = row["lines"] or ""
        return Station(
            id=int(row["id"]),
            gtfs_stop_id=str(row["gtfs_stop_id"]),
            complex_id=row["complex_id"],
            name=str(row["name"]),
            borough=str(row["borough"] or ""),
            branch_line=str(row["branch_line"] or ""),
            latitude=float(row["latitude"]),
            longitude=float(row["longitude"]),
            lines=[line.strip() for line in raw_lines.split(",") if line.strip()],
            accessible=int(row["accessible"] or 0),
            ada_notes=str(row["ada_notes"] or ""),
            north_label=str(row["north_label"] or "Uptown"),
            south_label=str(row["south_label"] or "Downtown"),
        )

    def load_graph_snapshot(
        self,
    ) -> tuple[
        list[Station],
        list[StationEntrance],
        list[TrackEdge],
        list[TransferConnection],
        list[TrackShape],
    ]:
        """Load all static transit tables in one single SQLite connection for fast boot."""
        with self._connect() as conn:
            stations = [
                self._row_to_station(r)
                for r in conn.execute("SELECT * FROM stations ORDER BY name, id").fetchall()
            ]
            entrances = [
                StationEntrance.model_construct(
                    id=int(r["id"]),
                    station_id=int(r["station_id"]),
                    gtfs_stop_id=str(r["gtfs_stop_id"]),
                    latitude=float(r["latitude"]),
                    longitude=float(r["longitude"]),
                    description=str(r["description"] or "Entrance"),
                    entrance_type=str(r["entrance_type"] or "Stair"),
                    accessible=bool(r["accessible"]),
                    entry_allowed=bool(r["entry_allowed"]),
                    exit_allowed=bool(r["exit_allowed"]),
                )
                for r in conn.execute("SELECT * FROM station_entrances ORDER BY station_id, id").fetchall()
            ]
            edges = [
                TrackEdge.model_construct(
                    line_id=str(r["line_id"]),
                    from_stop_id=str(r["from_stop_id"]),
                    to_stop_id=str(r["to_stop_id"]),
                    travel_seconds=int(r["travel_seconds"]),
                    daytime=bool(r["daytime"]),
                )
                for r in conn.execute(
                    "SELECT line_id, from_stop_id, to_stop_id, travel_seconds, daytime FROM track_edges"
                ).fetchall()
            ]
            transfers = [
                TransferConnection.model_construct(
                    from_stop_id=str(r["from_stop_id"]),
                    to_stop_id=str(r["to_stop_id"]),
                    min_transfer_time=int(r["min_transfer_time"]),
                )
                for r in conn.execute(
                    "SELECT from_stop_id, to_stop_id, min_transfer_time FROM station_transfers"
                ).fetchall()
            ]
            shapes = [
                TrackShape.model_construct(
                    shape_id=str(r["shape_id"]),
                    line_id=str(r["line_id"]),
                    color=str(r["color"]),
                    coordinates=json.loads(r["coordinates_json"]),
                )
                for r in conn.execute(
                    "SELECT shape_id, line_id, color, coordinates_json FROM track_shapes ORDER BY line_id, shape_id"
                ).fetchall()
            ]
        return stations, entrances, edges, transfers, shapes

    def list_favorites(self, user_id: str) -> list[FavoriteItem]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT f.id, f.station_id, f.gtfs_stop_id, f.route_id,
                       s.name AS station_name, s.borough, s.accessible, s.lines,
                       s.latitude, s.longitude
                FROM favorites f
                LEFT JOIN stations s ON f.station_id = s.id
                WHERE f.user_id = ?
                ORDER BY f.created_at DESC, f.id DESC
                """,
                (user_id,),
            ).fetchall()
            items: list[FavoriteItem] = []
            for r in rows:
                raw_lines = r["lines"] or ""
                items.append(
                    FavoriteItem(
                        id=int(r["id"]),
                        station_id=int(r["station_id"]) if r["station_id"] is not None else None,
                        gtfs_stop_id=r["gtfs_stop_id"],
                        station_name=r["station_name"],
                        borough=r["borough"],
                        accessible=bool(r["accessible"]) if r["accessible"] is not None else False,
                        route_id=r["route_id"],
                        lines=[line.strip() for line in raw_lines.split(",") if line.strip()],
                        latitude=float(r["latitude"]) if r["latitude"] is not None else None,
                        longitude=float(r["longitude"]) if r["longitude"] is not None else None,
                    )
                )
            return items

    def add_favorite(
        self, user_id: str, *, station_id: int | None = None, route_id: str | None = None
    ) -> tuple[int, bool]:
        with self._connect() as conn:
            gtfs_id: str | None = None
            if station_id is not None:
                st = conn.execute("SELECT gtfs_stop_id FROM stations WHERE id = ?", (station_id,)).fetchone()
                if st is None:
                    raise ValueError("Station not found")
                gtfs_id = str(st["gtfs_stop_id"])
                existing = conn.execute(
                    "SELECT id FROM favorites WHERE user_id = ? AND station_id = ? AND route_id IS NULL",
                    (user_id, station_id),
                ).fetchone()
                if existing:
                    return int(existing["id"]), True
            elif route_id:
                route_id = route_id.strip().upper()
                existing = conn.execute(
                    "SELECT id FROM favorites WHERE user_id = ? AND route_id = ? AND station_id IS NULL",
                    (user_id, route_id),
                ).fetchone()
                if existing:
                    return int(existing["id"]), True
            else:
                raise ValueError("Must provide station_id or route_id")

            cur = conn.execute(
                "INSERT INTO favorites (user_id, station_id, gtfs_stop_id, route_id) VALUES (?, ?, ?, ?)",
                (user_id, station_id, gtfs_id, route_id),
            )
            conn.commit()
            return int(cur.lastrowid or 0), False

    def remove_favorite(self, user_id: str, favorite_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM favorites WHERE id = ? AND user_id = ?",
                (favorite_id, user_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def list_commutes(self, user_id: str) -> list[SavedCommute]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, name, origin_label, origin_lat, origin_lon,
                       dest_label, dest_lat, dest_lon, mode, arrive_by,
                       buffer_profile, accessible_only
                FROM saved_commutes
                WHERE user_id = ?
                ORDER BY created_at DESC, id DESC
                """,
                (user_id,),
            ).fetchall()
            return [
                SavedCommute(
                    id=int(r["id"]),
                    name=str(r["name"]),
                    origin_label=str(r["origin_label"]),
                    origin_lat=float(r["origin_lat"]),
                    origin_lon=float(r["origin_lon"]),
                    dest_label=str(r["dest_label"]),
                    dest_lat=float(r["dest_lat"]),
                    dest_lon=float(r["dest_lon"]),
                    mode="leave_now" if r["mode"] == "leave_now" else "arrive_by",
                    arrive_by=str(r["arrive_by"] or "09:00"),
                    buffer_profile=(
                        "tight"
                        if r["buffer_profile"] == "tight"
                        else "standard"
                        if r["buffer_profile"] == "standard"
                        else "zero_risk"
                    ),
                    accessible_only=bool(r["accessible_only"]),
                )
                for r in rows
            ]

    def add_commute(self, user_id: str, payload: CommuteCreateRequest) -> SavedCommute:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO saved_commutes (
                    user_id, name, origin_label, origin_lat, origin_lon,
                    dest_label, dest_lat, dest_lon, mode, arrive_by,
                    buffer_profile, accessible_only
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    payload.name.strip(),
                    payload.origin_label.strip(),
                    payload.origin_lat,
                    payload.origin_lon,
                    payload.dest_label.strip(),
                    payload.dest_lat,
                    payload.dest_lon,
                    payload.mode,
                    payload.arrive_by,
                    payload.buffer_profile,
                    1 if payload.accessible_only else 0,
                ),
            )
            conn.commit()
            cid = int(cur.lastrowid or 0)
        return SavedCommute(
            id=cid,
            name=payload.name.strip(),
            origin_label=payload.origin_label.strip(),
            origin_lat=payload.origin_lat,
            origin_lon=payload.origin_lon,
            dest_label=payload.dest_label.strip(),
            dest_lat=payload.dest_lat,
            dest_lon=payload.dest_lon,
            mode=payload.mode,
            arrive_by=payload.arrive_by,
            buffer_profile=payload.buffer_profile,
            accessible_only=payload.accessible_only,
        )

    def remove_commute(self, user_id: str, commute_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM saved_commutes WHERE id = ? AND user_id = ?",
                (commute_id, user_id),
            )
            conn.commit()
            return cur.rowcount > 0
