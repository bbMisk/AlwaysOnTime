# AlwaysOnTime

**Real-time NYC Subway reliability & Leave-By route planner** — built to answer the one question ordinary map apps ignore:

> *"If I need to be there by 9:00 AM — and I miss the train I was aiming for — when do I actually need to walk out the door?"*

AlwaysOnTime combines all **8 live public MTA GTFS-RT subway feeds**, official **Mercury Service Alerts**, **NYC Transit Elevator & Escalator Outages**, and **496 NYC subway stations** (with **2,106 official entrances** and **real curved GTFS `shapes.txt` track geometry**) in a clean, map-first transit application. **Zero API keys are required to run locally.**

---

## Architecture (v3 Ground-Up Refactor)

AlwaysOnTime v3 separates the pure transit routing & scoring engine from async I/O and renders the NYC subway network on a 60fps WebGL map:

| Layer | Technology | Responsibility |
|---|---|---|
| **Frontend** (`frontend/`) | React 19, strict TypeScript, Tailwind CSS v4, TanStack Query, MapLibre GL JS | 100vw×100vh OpenFreeMap vector map (`positron`/`dark`), real curved GTFS tracks, 300+ live trains, floating glass transit rail, inline step-by-step itinerary drill-down, live station countdown board |
| **API & Services** (`backend/app/api/`, `services/`) | FastAPI, Pydantic v2, explicit DI container (`AppContainer`) | Typed `/api/v1/*` contracts, interactive OpenAPI docs (`/api/docs`), async orchestration |
| **Pure Routing Engine** (`backend/app/engine/`) | Zero-I/O pure Python | State-expanded Dijkstra, multi-corridor discovery, Arrive-By / Zero-Risk missed-train backup calculator, transparent 0–100 reliability scoring, exact polyline shape slicing, station-line elevator matching |
| **Infrastructure** (`backend/app/infrastructure/`) | Async `httpx`, SQLite repository, `itsdangerous` signed guest sessions | Concurrent GTFS-RT + Mercury + ENE fetching with TTL caching, offline-resilient 52 KB gzipped NYC snapshot (`nyc_subway_seed.json.gz`), Nominatim/OSRM geocoding & walking routes |

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/API.md](docs/API.md) for deep dives.

---

## Quick Start (Zero API Keys Required)

### 1. Run the compiled app (single server)

```bash
# Backend virtualenv
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"

# Frontend build
cd ../frontend
npm install
npm run build

# Start AlwaysOnTime on http://127.0.0.1:8000
cd ..
make run
```

Open **http://127.0.0.1:8000** (and interactive API docs at **http://127.0.0.1:8000/api/docs**).

### 2. Development mode (hot reload)

Run two terminals:

```bash
make dev-backend   # FastAPI + uvicorn --reload on :8000
make dev-frontend  # Vite HMR dev server on :5173 (proxies /api -> :8000)
```

---

## Side-by-Side Comparison vs Previous Version (v2)

The previous Flask + Jinja + Leaflet rewrite is preserved untouched on branch `v2-flask` (and original repo commit tagged `v1-original`) with a local git worktree at `../AlwaysOnTime-v2`.

Launch both versions simultaneously with a draggable 50/50 split-screen comparison studio:

```bash
make compare
# or: ./scripts/compare.sh
```

| URL | What it serves |
|---|---|
| **http://127.0.0.1:8080** | Interactive side-by-side studio (50/50 split, Mobile 390px split, Previous Only, New v3 Only) |
| **http://127.0.0.1:5055** | Previous version (`v2-flask`: Flask + Jinja + HTMX + Leaflet) |
| **http://127.0.0.1:8000** | New v3 refactor (`main`: FastAPI + React 19 + TypeScript + MapLibre GL) |

---

## Key Features

- **Arrive-By & Zero-Risk Leave-By Mode**: Enter your target arrival time and choose **Standard** or **Zero-Risk** buffer. AlwaysOnTime works backward from real-time train arrivals to compute the exact door-departure time so even your **next backup train** arrives before your deadline.
- **Transparent Reliability Scoring (0–100)**: Every route explains *why* it earned its score — active Mercury suspensions/delays, headways, missed-train slip, transfer friction, and station-line-matched ADA elevator outages.
- **Curved NYC Subway WebGL Map**: Real simplified GTFS `shapes.txt` track geometry, clickable 496-station layer, 300+ live train dots, route leg hover highlighting, and light/dark vector basemaps (OpenFreeMap).
- **Live Station Countdown Board**: Click any station on the map or in search results for live Uptown/Downtown arrivals, complex transfers, official entrances, and one-click From/To routing.
- **ADA Accessibility Mode**: Restricts routing to fully accessible stations and cross-checks live MTA ENE elevator outages against the exact station & line.
- **Line Watch & Saved Stations**: Signed HttpOnly guest sessions work immediately out of the box (optional Firebase Google Sign-In supported via `.env`).
- **Bilingual UI**: Instant English / Spanish (`EN` / `ES`) toggle.

---

## Quality & Maintenance

```bash
make check          # Runs ruff, mypy, pytest, tsc --noEmit, vitest, and vite build
make refresh-data   # Re-fetches fresh MTA GTFS + shapes.txt + NY Open Data snapshot
```

### Docker Deployment

```bash
docker build -t alwaysontime:v3 .
docker run -p 8000:8000 alwaysontime:v3
```
