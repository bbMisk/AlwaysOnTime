"""Explicit dependency container (no hidden module-level singletons)."""

from __future__ import annotations

import logging

from app.config import Settings
from app.engine.graph import TransitGraph
from app.infrastructure.auth import AuthManager
from app.infrastructure.database import TransitRepository
from app.infrastructure.geocoding import GeocodingClient
from app.infrastructure.mta_realtime import MTARealtimeClient
from app.infrastructure.mta_static import (
    fetch_live_mta_dataset,
    load_seed_snapshot,
    save_seed_snapshot,
)
from app.services.commutes import CommuteService
from app.services.favorites import FavoritesService
from app.services.network import NetworkService
from app.services.planner import PlannerService
from app.services.stations import StationService

logger = logging.getLogger(__name__)


class AppContainer:
    """Wires all infrastructure adapters, pure graph engine, and application services."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.repo = TransitRepository(settings.resolved_db_path)
        self.repo.init_schema()
        self._ensure_seeded()

        self.graph = self._build_graph()
        self.mta = MTARealtimeClient(
            allow_remote=settings.aot_allow_remote,
            api_key=settings.mta_api_key,
        )
        self.geocoder = GeocodingClient(
            allow_remote=settings.aot_allow_remote,
            ors_api_key=settings.ors_api_key,
        )
        self.auth = AuthManager(
            secret_key=settings.resolved_secret_key,
            secure_cookies=settings.is_production,
            firebase_credentials_path=settings.firebase_credentials_path,
        )

        self.planner = PlannerService(self.graph, self.mta, self.geocoder)
        self.network = NetworkService(self.graph, self.mta)
        self.stations = StationService(self.graph, self.mta)
        self.favorites = FavoritesService(self.repo, self.mta)
        self.commutes = CommuteService(self.repo, self.planner)

    def _ensure_seeded(self) -> None:
        if self.repo.is_seeded():
            return
        dataset = load_seed_snapshot()
        if dataset is None and self.settings.aot_allow_live_seed:
            logger.info("No local snapshot found; fetching live MTA static dataset...")
            dataset = fetch_live_mta_dataset()
            try:
                save_seed_snapshot(dataset)
            except OSError as exc:
                logger.warning("Could not cache MTA snapshot: %s", exc)
        if dataset is None:
            raise RuntimeError("No MTA transit snapshot available to seed SQLite database.")
        stats = self.repo.seed_dataset(dataset)
        logger.info("Seeded AlwaysOnTime v3 SQLite store: %s", stats)

    def _build_graph(self) -> TransitGraph:
        stations, entrances, edges, transfers, shapes = self.repo.load_graph_snapshot()
        return TransitGraph(
            stations=stations,
            track_edges=edges,
            transfers=transfers,
            track_shapes=shapes,
            entrances=entrances,
        )

    async def aclose(self) -> None:
        await self.mta.aclose()
        await self.geocoder.aclose()
