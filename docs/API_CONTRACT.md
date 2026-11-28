# AlwaysOnTime API Contract

## Pages (HTML)

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/` and `/route` | NYC Subway Route Planner |
| `GET` | `/dashboard` | Live System Status, Active Alerts, ADA Outages & Live Map |
| `GET` | `/station/<id>` | Live Station Departure Board, Entrances & Transfer Complex |
| `GET` | `/favorites` | Saved Stations, Watched Lines & Personalized Alerts |
| `GET` | `/login` | Sign-In / Guest Session Status |

## Health & System Status

| Method | Path | Response |
| --- | --- | --- |
| `GET` | `/health` | `{"status": "ok", "version": "2.0.0", "stations": 496}` |
| `GET` | `/api/status` | HTMX HTML fragment — per-line live MTA service status |
| `GET` | `/api/status/json` | JSON summary with overall status, counts, and per-line array |
| `GET` | `/api/alerts` | HTMX HTML fragment — active MTA Mercury alerts (`?line=A&upcoming=1`) |
| `GET` | `/api/alerts/json` | JSON list of filtered MTA Mercury alerts |
| `GET` | `/api/accessibility` | HTMX HTML fragment — ADA station stats & active elevator outages |
| `GET` | `/api/accessibility/json` | JSON ADA stats, active outages, and affected accessible stations |
| `GET` | `/api/stations` | JSON station directory (`?line=L&accessible=1&q=times`) |
| `GET` | `/api/vehicles` | JSON live NYC subway trains mapped from GTFS-RT `vehicle.stop_id` |

## Route Planning & Geocoding

| Method | Path | Request / Response |
| --- | --- | --- |
| `GET` | `/api/route/search?q=<query>` | Autocomplete local stations, NYC landmarks, and Photon addresses |
| `GET` | `/api/route/reverse?lat=<f>&lon=<f>` | Reverse geocode coordinates into concise NYC address |
| `POST` | `/api/route/plan` | JSON body `{origin, destination, origin_lat?, origin_lon?, dest_lat?, dest_lon?, accessible_only?}` → multi-strategy routes with `segments`, `trains`, `catchability`, `reliability_score`, `delays`, and `elevator_alerts` |

## Station Arrivals

| Method | Path | Response |
| --- | --- | --- |
| `GET` | `/api/station/<id>/arrivals` | HTMX HTML fragment grouped by Northbound / Southbound |
| `GET` | `/api/station/<id>/arrivals?format=json` | JSON `{station_id, gtfs_stop_id, station_name, northbound, southbound, arrivals}` |

## Favorites & Auth

| Method | Path | Response |
| --- | --- | --- |
| `GET` | `/api/favorites` | List current session/user's saved stations & watched lines |
| `POST` | `/api/favorites` | Body `{station_id}` or `{route_id}` (idempotent) |
| `DELETE` | `/api/favorites/<id>` | Delete favorite owned by current session/user |
| `GET` | `/api/favorites/alerts` | Personalized alerts & elevator outages (`?format=json` optional) |
| `GET` | `/api/auth/status` | `{authenticated, provider, user?}` |
| `POST` | `/api/auth/login` | Body `{token}` — verifies Firebase ID token (`401` invalid, `503` unconfigured) |
| `POST` | `/api/auth/logout` | Clears authenticated session |
