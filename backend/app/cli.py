"""CLI commands for AlwaysOnTime maintenance (e.g. live MTA static refresh)."""

from __future__ import annotations

import argparse
import logging

from app.config import Settings
from app.infrastructure.database import TransitRepository
from app.infrastructure.mta_static import fetch_live_mta_dataset, save_seed_snapshot


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="alwaysontime-cli")
    sub = parser.add_subparsers(dest="command", required=True)

    refresh_p = sub.add_parser("refresh-data", help="Fetch latest official MTA GTFS + NY Open Data")
    refresh_p.add_argument("--no-snapshot", action="store_true", help="Do not overwrite bundled snapshot")

    args = parser.parse_args()
    settings = Settings()

    if args.command == "refresh-data":
        dataset = fetch_live_mta_dataset()
        if not args.no_snapshot:
            save_seed_snapshot(dataset)
        repo = TransitRepository(settings.resolved_db_path)
        repo.init_schema()
        stats = repo.seed_dataset(dataset)
        print(f"Refreshed MTA v3 transit store: {stats}")


if __name__ == "__main__":
    main()
