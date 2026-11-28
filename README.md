# AlwaysOnTime

**A real-time NYC Subway reliability & route planner built with Python, Flask, HTMX, and Leaflet.**

Instead of showing a single opaque transit route, AlwaysOnTime scores multiple NYC subway corridors against **live MTA GTFS-Realtime departures**, **official Mercury service alerts**, **real station entrances**, and **live elevator outages** — so you know whether you will actually catch the train, what your backup train is, and what alternate line to take when disruptions hit.

---

## Features

- **Real-Time Multi-Corridor Route Planner (`/`)**
  - State-expanded Dijkstra router built from official MTA GTFS schedules (`stops`, `stop_times`, `transfers`) and NY Open Data station complexes (496 stations, 1,918 directed express/local rail edges, 152 in-system complex transfers, 2,106 official subway entrances).
  - Evaluates multiple distinct NYC subway corridors against **live shared-trunk arrivals** (e.g., catching whichever `A/C/E` or `N/Q/R/W` train arrives next on your leg) and ranks routes into:
    - **Safest Bet** — highest reliability score, disruption avoidance, comfortable catchability margin, and live backup train.
    - **Fastest** — shortest actual door-to-door time including real-time platform wait.
    - **Least Walking** — minimizes door-to-entrance and exit-to-door walking using official MTA entrance coordinates.
    - **Smart Contingency** — automatically generated alternate route bypassing lines with active delays or suspensions.
  - **ADA Accessible Routing** — toggle wheelchair-accessible stations only, automatically filtering out stations with active MTA ADA elevator outages.
  - **Interactive Route Map Modal** — turn-by-turn steps, expandable stop lists, color-coded multi-leg MTA polylines, walking paths, and optional live GPS tracking.
- **Live NYC Subway Dashboard (`/dashboard`)**
  - Line-by-line status board across all 26 NYC subway lines derived from MTA's official Mercury `camsys/subway-alerts.json` feed.
  - Interactive Leaflet subway map with light/dark OpenStreetMap basemaps, all 496 stations (filterable by line, name, and ADA status), and **300+ live subway trains** mapped from GTFS-RT `vehicle.stop_id`.
  - Real-time MTA elevator & escalator outage tracker (`nyct_ene.json`) matched by station name and line overlap.
- **Station Departure Boards (`/station/<id>`)**
  - Strictly station-filtered real-time departures split by direction (Uptown / Downtown with official MTA direction labels and trip terminal destinations), auto-refreshing via HTMX every 30 seconds.
  - In-system complex transfer links, station-specific elevator outages and alerts, official entrance list, and mini entrance map.
- **Favorites & Personalized Alerts (`/favorites`)**
  - Watch subway lines and save regular stations in an isolated per-browser session (or optional Firebase Auth) to receive personalized delay and elevator outage alerts.
- **Bilingual (EN / ES) & Light / Dark Mode** — persisted across navigation.

---

## Quick Start (Zero API Keys Required)

All NYC MTA subway GTFS-Realtime, Mercury Alerts, Elevator Outage, and NY Open Data endpoints used by AlwaysOnTime are public — **no API keys are needed to run locally**.

```bash
# 1. Clone the repository
git clone https://github.com/bbMisk/AlwaysOnTime.git
cd AlwaysOnTime

# 2. Create and activate a virtual environment (Python 3.12+)
python3 -m venv .venv
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Run the development server (boots in <0.1s using bundled MTA snapshot)
flask --app app.main run --port 5001 --debug
```

Open [http://127.0.0.1:5001](http://127.0.0.1:5001) in your browser.

### Refreshing Static MTA Data

AlwaysOnTime ships with a compact 45 KB compressed snapshot (`app/data/nyc_subway_seed.json.gz`) built from official MTA static GTFS and NY Open Data so local startup, Docker builds, and CI tests work immediately without waiting on large downloads.

To pull the latest official MTA stations, entrances, ADA flags, transfers, and track run times at any time (preserving saved favorites):

```bash
flask --app app.main refresh-data
```

---

## Architecture

```text
app/
├── factory.py                 # Flask app factory, security headers, CLI commands
├── main.py                    # WSGI entry point
├── db.py                      # SQLite schema v2, migrations, idempotent seeding
├── models.py                  # Station, StationEntrance, RouteMeta, Favorite
├── i18n.py                    # EN / ES translations with session persistence
├── data/
│   └── nyc_subway_seed.json.gz
├── services/
│   ├── transit_data.py        # Official MTA GTFS + NY Open Data importer
│   ├── mta_feeds.py           # Thread-safe GTFS-RT, Mercury alerts & live trains
│   ├── accessibility.py       # Real-time MTA elevator/escalator outage matcher
│   ├── geocoding.py           # Local stations/landmarks + Photon/Nominatim + walking
│   └── routing.py             # State-expanded Dijkstra + multi-corridor planner
├── blueprints/                # route, status, station, favorites, alerts, auth
├── templates/                 # Semantic Jinja2 views + HTMX partials
└── static/                    # Vignelli-inspired CSS + modular ES scripts
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/API_CONTRACT.md](docs/API_CONTRACT.md) for full details.

---

## Testing & Linting

Tests run completely offline against isolated temporary SQLite databases:

```bash
ruff check app tests
pytest -v
```

---

## Deployment

### Docker

```bash
docker build -t alwaysontime .
docker run -p 5001:5001 -e SECRET_KEY=$(openssl rand -hex 32) alwaysontime
```

### Render / Railway / Fly.io

Includes `render.yaml`, `Procfile`, and `Dockerfile` configured with `gunicorn` and `/health` readiness checks.

---

## License

MIT — see [LICENSE](LICENSE).
