"""SQLite database initialization, schema migrations, and idempotent MTA seeding."""

from __future__ import annotations

import logging
import os
import sqlite3
from typing import Any

from flask import current_app, g

from app.services.transit_data import (
    fetch_live_mta_dataset,
    load_seed_snapshot,
    save_seed_snapshot,
)

logger = logging.getLogger(__name__)

SCHEMA_VERSION = "2"


def get_db_path() -> str:
    """Resolve the active SQLite database path from Flask app config."""
    configured = current_app.config.get("DATABASE")
    if configured:
        return configured
    return os.path.join(current_app.instance_path, "alwaysontime.db")


def get_db() -> sqlite3.Connection:
    """Get or create a per-request SQLite connection."""
    if "db" not in g:
        db_path = get_db_path()
        if db_path != ":memory:":
            parent = os.path.dirname(os.path.abspath(db_path))
            os.makedirs(parent, exist_ok=True)
        conn = sqlite3.connect(db_path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        if db_path != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL")
        g.db = conn
    return g.db


def close_db(e: BaseException | None = None) -> None:
    """Close the per-request SQLite connection if open."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _table_columns(db: sqlite3.Connection, table_name: str) -> set[str]:
    rows = db.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row["name"] for row in rows}


def init_db() -> None:
    """Initialize or migrate database schema cleanly."""
    db = get_db()

    # Check if an older v1 stations table exists without gtfs_stop_id
    existing_station_cols = _table_columns(db, "stations")
    if existing_station_cols and "gtfs_stop_id" not in existing_station_cols:
        logger.info("Upgrading legacy v1 schema to v2 (adding gtfs_stop_id & transit graph tables)")
        db.execute("PRAGMA foreign_keys = OFF")
        db.execute("DROP TABLE IF EXISTS station_entrances")
        db.execute("DROP TABLE IF EXISTS line_sequences")
        db.execute("DROP TABLE IF EXISTS route_insights")
        db.execute("DROP TABLE IF EXISTS route_patterns")
        db.execute("DROP TABLE IF EXISTS alerts_cache")
        db.execute("DROP TABLE IF EXISTS stations")
        db.execute("PRAGMA foreign_keys = ON")

    db.executescript(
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
            north_label TEXT DEFAULT 'Northbound / Uptown',
            south_label TEXT DEFAULT 'Southbound / Downtown',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE INDEX IF NOT EXISTS idx_stations_gtfs ON stations(gtfs_stop_id);
        CREATE INDEX IF NOT EXISTS idx_stations_complex ON stations(complex_id);
        CREATE INDEX IF NOT EXISTS idx_stations_name ON stations(name);

        CREATE TABLE IF NOT EXISTS station_entrances (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            station_id INTEGER NOT NULL,
            gtfs_stop_id TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            description TEXT DEFAULT 'Entrance',
            entrance_type TEXT DEFAULT 'Stair',
            accessible INTEGER DEFAULT 0,
            entry_allowed INTEGER DEFAULT 1,
            exit_allowed INTEGER DEFAULT 1,
            FOREIGN KEY (station_id) REFERENCES stations(id) ON DELETE CASCADE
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

        CREATE INDEX IF NOT EXISTS idx_edges_from ON track_edges(from_stop_id);
        CREATE INDEX IF NOT EXISTS idx_edges_line ON track_edges(line_id);

        CREATE TABLE IF NOT EXISTS station_transfers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            from_stop_id TEXT NOT NULL,
            to_stop_id TEXT NOT NULL,
            min_transfer_time INTEGER NOT NULL DEFAULT 180,
            UNIQUE(from_stop_id, to_stop_id)
        );

        CREATE INDEX IF NOT EXISTS idx_transfers_from ON station_transfers(from_stop_id);

        CREATE TABLE IF NOT EXISTS routes_meta (
            route_id TEXT PRIMARY KEY,
            short_name TEXT NOT NULL,
            long_name TEXT DEFAULT '',
            color TEXT NOT NULL DEFAULT '#808183',
            text_color TEXT NOT NULL DEFAULT '#FFFFFF',
            sort_order INTEGER DEFAULT 999
        );

        CREATE TABLE IF NOT EXISTS favorites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            station_id INTEGER,
            gtfs_stop_id TEXT,
            route_id TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (station_id) REFERENCES stations(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_favorites_user ON favorites(user_id);
        """
    )

    # Migrate legacy favorites table if missing gtfs_stop_id column
    fav_cols = _table_columns(db, "favorites")
    if "gtfs_stop_id" not in fav_cols:
        db.execute("ALTER TABLE favorites ADD COLUMN gtfs_stop_id TEXT")

    db.execute(
        "INSERT OR REPLACE INTO metadata (key, value) VALUES ('schema_version', ?)",
        (SCHEMA_VERSION,),
    )
    db.commit()


def seed_from_dataset(dataset: dict[str, Any]) -> dict[str, int]:
    """Upsert MTA stations, entrances, edges, transfers, and routes without breaking favorites."""
    db = get_db()

    stations = dataset.get("stations", [])
    entrances = dataset.get("entrances", [])
    track_edges = dataset.get("track_edges", [])
    transfers = dataset.get("transfers", [])
    routes = dataset.get("routes", [])

    # Upsert stations preserving primary keys for existing gtfs_stop_id rows
    for st in stations:
        db.execute(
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
                st["gtfs_stop_id"],
                st.get("complex_id"),
                st["name"],
                st.get("borough", ""),
                st.get("branch_line", ""),
                st["latitude"],
                st["longitude"],
                st.get("lines", ""),
                int(st.get("accessible", 0)),
                st.get("ada_notes", ""),
                st.get("north_label", "Northbound / Uptown"),
                st.get("south_label", "Southbound / Downtown"),
            ),
        )

    # Map gtfs_stop_id -> station_id
    stop_to_id = {
        row["gtfs_stop_id"]: row["id"]
        for row in db.execute("SELECT id, gtfs_stop_id FROM stations").fetchall()
    }

    # Re-link any favorites that have gtfs_stop_id
    db.execute(
        """
        UPDATE favorites
        SET station_id = (SELECT id FROM stations WHERE stations.gtfs_stop_id = favorites.gtfs_stop_id)
        WHERE gtfs_stop_id IS NOT NULL
        """
    )

    # Replace entrances, edges, transfers, routes cleanly
    db.execute("DELETE FROM station_entrances")
    entrance_rows = [
        (
            stop_to_id[ent["gtfs_stop_id"]],
            ent["gtfs_stop_id"],
            ent["latitude"],
            ent["longitude"],
            ent.get("description", "Entrance"),
            ent.get("entrance_type", "Stair"),
            int(ent.get("accessible", 0)),
            int(ent.get("entry_allowed", 1)),
            int(ent.get("exit_allowed", 1)),
        )
        for ent in entrances
        if ent.get("gtfs_stop_id") in stop_to_id
    ]
    db.executemany(
        """
        INSERT INTO station_entrances (
            station_id, gtfs_stop_id, latitude, longitude,
            description, entrance_type, accessible, entry_allowed, exit_allowed
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        entrance_rows,
    )

    db.execute("DELETE FROM track_edges")
    db.executemany(
        """
        INSERT OR REPLACE INTO track_edges (line_id, from_stop_id, to_stop_id, travel_seconds, daytime)
        VALUES (?, ?, ?, ?, ?)
        """,
        [
            (
                e["line_id"],
                e["from_stop_id"],
                e["to_stop_id"],
                int(e["travel_seconds"]),
                int(e.get("daytime", 1)),
            )
            for e in track_edges
        ],
    )

    db.execute("DELETE FROM station_transfers")
    db.executemany(
        """
        INSERT OR REPLACE INTO station_transfers (from_stop_id, to_stop_id, min_transfer_time)
        VALUES (?, ?, ?)
        """,
        [
            (t["from_stop_id"], t["to_stop_id"], int(t.get("min_transfer_time", 180)))
            for t in transfers
        ],
    )

    db.execute("DELETE FROM routes_meta")
    db.executemany(
        """
        INSERT OR REPLACE INTO routes_meta (route_id, short_name, long_name, color, text_color, sort_order)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [
            (
                r["route_id"],
                r.get("short_name", r["route_id"]),
                r.get("long_name", ""),
                r.get("color", "#808183"),
                r.get("text_color", "#FFFFFF"),
                int(r.get("sort_order", 999)),
            )
            for r in routes
        ],
    )

    generated_at = dataset.get("generated_at", "")
    if generated_at:
        db.execute(
            "INSERT OR REPLACE INTO metadata (key, value) VALUES ('data_generated_at', ?)",
            (generated_at,),
        )

    db.commit()

    # Invalidate in-memory transit graph cache after DB update
    try:
        from app.services.routing import reset_graph_cache

        reset_graph_cache()
    except Exception:
        pass

    stats = {
        "stations": len(stations),
        "entrances": len(entrance_rows),
        "track_edges": len(track_edges),
        "transfers": len(transfers),
        "routes": len(routes),
    }
    logger.info("Seeded database: %s", stats)
    return stats


def ensure_seeded(force: bool = False) -> bool:
    """Seed the database once from bundled snapshot (fast & offline-safe)."""
    db = get_db()
    station_count = db.execute("SELECT COUNT(*) AS cnt FROM stations").fetchone()["cnt"]
    edge_count = db.execute("SELECT COUNT(*) AS cnt FROM track_edges").fetchone()["cnt"]

    if not force and station_count > 0 and edge_count > 0:
        return False

    dataset = load_seed_snapshot()
    if dataset is None and current_app.config.get("ALLOW_LIVE_SEED", True):
        logger.info("Bundled snapshot not found; fetching live MTA dataset...")
        dataset = fetch_live_mta_dataset()
        try:
            save_seed_snapshot(dataset)
        except OSError as exc:
            logger.warning("Could not save seed snapshot: %s", exc)

    if not dataset:
        logger.error("No transit dataset available to seed database.")
        return False

    seed_from_dataset(dataset)
    return True


def refresh_from_live_mta(update_snapshot: bool = True) -> dict[str, int]:
    """Explicitly refresh transit tables from official live MTA endpoints."""
    dataset = fetch_live_mta_dataset()
    if update_snapshot:
        save_seed_snapshot(dataset)
    return seed_from_dataset(dataset)
