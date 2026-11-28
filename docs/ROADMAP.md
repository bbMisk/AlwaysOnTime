# Roadmap

## Completed (v2.0)

- [x] Official MTA static GTFS + NY Open Data importer (`stations`, `entrances`, `track_edges`, `transfers`, `routes_meta`) with compressed offline-safe seed snapshot and `flask refresh-data` CLI
- [x] Exact station-filtered & direction-aware live GTFS-RT departures with terminal destinations
- [x] Official MTA Mercury Subway Alerts integration & per-line live status dashboard
- [x] Real-time elevator/escalator outage tracking matched by station name and line overlap
- [x] Live NYC subway train positions mapped from GTFS-RT `vehicle.stop_id`
- [x] Transfer-aware state-expanded Dijkstra router with shared-trunk live arrivals, reliability scoring, ADA-only routing, and Smart Contingency fallbacks
- [x] Hardened auth, isolated guest favorites, EN/ES session i18n, Vignelli-inspired light/dark UI, Docker/Render configs, and comprehensive offline pytest + Ruff CI

## Future Ideas

- [ ] Departure-time / arrive-by schedule planning using static GTFS `calendar.txt` & `stop_times.txt`
- [ ] Optional NYC Bus & LIRR/Metro-North feeder legs
- [ ] Push / Web Notification alerts for watched commute lines
- [ ] Historical line reliability analytics (rolling delay frequency by hour of day)
