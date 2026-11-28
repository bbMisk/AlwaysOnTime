# AlwaysOnTime API v1 Reference

Interactive OpenAPI / Swagger documentation is served automatically at **`/api/docs`** (and ReDoc at **`/api/redoc`**, OpenAPI JSON at **`/api/openapi.json`**).

## Health

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Returns service health, version, station count, track shape count, and active feed cache status. |

## Route Planning & Geocoding

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/routes/plan` | Computes up to 5 distinct NYC subway corridors with live arrivals, curved GeoJSON leg geometry, transparent reliability breakdown, and **Leave-Now** or **Arrive-By** (`standard` / `zero_risk`) timing. |
| `GET` | `/api/v1/routes/search?q=...` | Fast hybrid autocomplete combining local NYC stations, landmarks, and NYC-bounded Photon addresses. |
| `GET` | `/api/v1/routes/reverse?lat=...&lon=...` | Reverse geocodes NYC coordinates to a concise street address. |

### Example `POST /api/v1/routes/plan` Request

```json
{
  "origin_lat": 40.6942,
  "origin_lon": -73.9866,
  "origin_name": "NYU Tandon (Downtown Brooklyn)",
  "dest_lat": 40.8075,
  "dest_lon": -73.9626,
  "dest_name": "Columbia University",
  "mode": "arrive_by",
  "target_arrival_epoch": 1764338400,
  "risk_profile": "zero_risk",
  "accessible_only": false,
  "avoid_lines": []
}
```

## Network, Tracks & Live Feeds

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/network/summary` | Live network status, active trains, alerts count, elevator outage count, and per-line status map (`good`, `delay`, `planned`, `suspended`). |
| `GET` | `/api/v1/network/shapes` | MapLibre-ready GeoJSON `FeatureCollection` of all 49 simplified MTA GTFS subway track shapes. |
| `GET` | `/api/v1/network/trains` | Live subway train markers (~300+ active trains mapped onto station coordinates from all 8 GTFS-RT feeds). |
| `GET` | `/api/v1/network/alerts?lines=1,A` | Active official MTA Mercury Service Alerts (optionally filtered by comma-separated line IDs). |
| `GET` | `/api/v1/network/elevators` | Active MTA ENE elevator and escalator outages across the subway system. |

## Stations & Live Countdown Board

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/stations` | All 496 NYC subway stations with coordinates, lines, borough, complex ID, ADA level, and direction labels. |
| `GET` | `/api/v1/stations/{gtfs_stop_id}` | Detailed station view with live Uptown/Downtown arrivals, complex transfer siblings, official entrances, active alerts, and station-line-matched elevator outages. |

## Auth & Personalization

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/auth/me` | Returns current authenticated user (signed HttpOnly guest session by default, or Firebase user when signed in). |
| `POST` | `/api/v1/auth/firebase` | Verifies a Firebase ID token (when Firebase Admin is configured on the server) and upgrades the session. |
| `POST` | `/api/v1/auth/logout` | Clears session cookie and falls back cleanly to a fresh guest session. |
| `GET` | `/api/v1/favorites` | Returns saved stations, watched subway lines, and alerts affecting watched lines. |
| `POST` | `/api/v1/favorites/stations` | Saves a station (`gtfs_stop_id`, `label`). |
| `DELETE` | `/api/v1/favorites/stations/{gtfs_stop_id}` | Removes a saved station. |
| `POST` | `/api/v1/favorites/lines` | Watches a subway line (`line_id`). |
| `DELETE` | `/api/v1/favorites/lines/{line_id}` | Unwatches a subway line. |
