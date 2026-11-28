# AlwaysOnTime v3 Architecture

AlwaysOnTime v3 was rebuilt from the ground up for long-term maintainability, strict static typing, testability without external network calls, and a genuine map-first transit UX.

## System Overview

```mermaid
flowchart LR
    UI["React 19 + TypeScript + MapLibre GL<br/>(frontend/src)"]
    API["FastAPI /api/v1/* + OpenAPI<br/>(backend/app/api)"]
    SVC["Application Services<br/>(Planner, Network, Stations, Favorites)"]
    ENG["Pure Zero-I/O Engine<br/>(TransitGraph, Router, Scoring, Matcher, Geo)"]
    INFRA["Async Infrastructure<br/>(httpx MTA GTFS-RT, Mercury, ENE, SQLite, Auth)"]
    MTA["Public MTA Feeds & OpenFreeMap Tiles"]

    UI -->|Typed JSON over /api/v1| API
    API --> SVC
    SVC --> ENG
    SVC --> INFRA
    INFRA --> MTA
    UI -->|Vector Tiles| MTA
```

## Backend Layered Design (`backend/app/`)

1. **`domain/` — Immutable Pydantic v2 Contracts**
   - `transit.py`: `Station`, `StationEntrance`, `TrackEdge`, `TransferConnection`, `TrackShape`, `SubwayRoute`, `StaticTransitDataset`.
   - `realtime.py`: `TrainArrival`, `LiveTrain`, `ServiceAlert`, `ElevatorOutage`, `NetworkSummary`.
   - `routing.py`: `RoutePlanRequest`, `RouteOption`, `RouteSegment`, `ReliabilityBreakdown`, `RoutePlanResponse`.
   - `user.py`: `UserIdentity`, `FavoriteStation`, `WatchedLine`, `FavoritesResponse`.

2. **`engine/` — Pure, Deterministic, Zero-I/O Core**
   - `geo.py`: Haversine distance, NYC 5-borough bounding box, iterative Ramer-Douglas-Peucker simplification, and exact point-to-segment polyline slicing (`slice_shape_between_points`).
   - `graph.py`: `TransitGraph` — builds adjacency lists and transfer tables from static records, computes equivalent parallel lines along shared corridors, slices real curved GTFS `shapes.txt` polylines for any planned leg, and exports the full subway network as MapLibre GeoJSON.
   - `router.py`: State-expanded Dijkstra over `(gtfs_stop_id, current_line_id)` with configurable transfer penalties, delay/suspension risk weights, `accessible_only` filtering, `avoid_lines` contingency corridors, and multi-corridor deduplication.
   - `scoring.py`: Computes live catchability (boardable primary train + missed-train backup), **Arrive-By / Zero-Risk** backward scheduling (`leave_by_epoch`, `backup_eta_epoch`, `meets_target`), and transparent 0–100 reliability breakdown.
   - `matcher.py`: Exact station-line elevator outage matching (requires BOTH station name similarity AND line overlap to avoid false positives) plus fast in-memory station/NYC landmark autocomplete.

3. **`infrastructure/` — Async I/O & Storage**
   - `mta_static.py`: Offline-first loader for `app/data/nyc_subway_seed.json.gz` (52.5 KB containing 496 stations, 2,106 entrances, 1,918 edges, 152 transfers, 29 routes, and 49 simplified GTFS track shapes) plus full live ETL refresh (`python -m app.cli refresh-mta`).
   - `mta_realtime.py`: Concurrent `httpx.AsyncClient` fetching of all 8 GTFS-RT feeds, Mercury Alerts JSON, and ENE Elevator Outages JSON with `TTLCache` and stale-on-error graceful degradation.
   - `database.py`: Clean SQLite repository storing static transit tables (`track_shapes`, `stations`, `entrances`, etc.) and user favorites/watched lines.
   - `geocoding.py`: NYC-bounded Nominatim autocomplete & OSRM walking directions with instant straight-line fallback.
   - `auth.py`: Signed `itsdangerous` HttpOnly guest session cookies (`aot_session`) and optional verified Firebase Admin ID token validation.

4. **`container.py` & `main.py` — Explicit Dependency Injection**
   - Zero module-level mutable singletons. `AppContainer` wires settings, repository, graph, HTTP client, cache, realtime feeds, and services inside FastAPI's `lifespan` context and tears them down cleanly on shutdown.

## Frontend Design (`frontend/src/`)

- **100vw × 100vh Map Canvas (`components/map/SubwayMap.tsx`)**: MapLibre GL JS WebGL renderer using zero-key OpenFreeMap `positron` (light) and `dark` vector styles, layered with real curved GTFS tracks, 496 interactive station dots, 300+ live trains, dashed walking connectors, entrance markers, and route-leg hover emphasis.
- **Floating Transit Rail (`components/layout/AppShell.tsx`)**: Desktop 410px floating Swiss-styled rail with translucent backdrop blur (and responsive collapsible bottom sheet on mobile).
- **Zero-Modal Inline Workflows**: Clicking **Steps** on any route card transitions smoothly inline to `RouteDetailView` while keeping the live map interactive and hovering legs highlighted.
- **Strict TypeScript + TanStack Query**: `src/types/api.ts` mirrors backend Pydantic schemas 1-to-1; background queries refresh live trains, alerts, and station countdowns without full-page reloads.
