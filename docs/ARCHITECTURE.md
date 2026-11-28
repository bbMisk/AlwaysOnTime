# AlwaysOnTime Architecture

## Design Principles

1. **Server-rendered & modular**: Flask + Jinja2 + HTMX handle live dashboard and departure board fragments; modular vanilla ES scripts power autocomplete and Leaflet maps with zero frontend build pipeline.
2. **Fast, offline-safe startup**: Static MTA topology (496 stations, 2,106 entrances, 1,918 directed express/local edges, 152 official transfers, 29 routes) is pre-compiled into `app/data/nyc_subway_seed.json.gz` (~45 KB) and idempotently loaded into SQLite on first boot (<50 ms). `flask --app app.main refresh-data` re-syncs from official MTA GTFS and NY Open Data without breaking user favorites.
3. **Resilient live MTA ingestion**: `app/services/mta_feeds.py` and `app/services/accessibility.py` maintain thread-safe TTL caches with stale-on-error fallback across all 8 NYCT GTFS-RT feeds, the Mercury `camsys/subway-alerts.json` feed, and `nyct_ene.json`.
4. **State-expanded transit routing**: `app/services/routing.py` models the NYC subway as a directed graph over `(gtfs_stop_id, line_id)` states:
   - Rail edges carry median weekday GTFS inter-station run times (naturally distinguishing express and local tracks).
   - Transfer edges combine same-station platform transfers and official `transfers.txt` / `complex_id` connections.
   - Multi-corridor candidate search discovers distinct subway trunks, evaluates shared-trunk live arrivals (e.g., `R/N/Q/W` or `A/C/E`), computes real catchability margins + backup trains, and triggers Smart Contingency routing when primary lines are delayed or suspended.
5. **Security**:
   - Strict server-side Firebase token verification (no fallback to untrusted client user IDs).
   - Isolated per-browser signed-cookie guest UUIDs for favorites when Firebase is not configured.
   - Same-origin CORS by default, `HttpOnly` + `SameSite=Lax` session cookies, XSS-escaped client rendering, and standard security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`).
