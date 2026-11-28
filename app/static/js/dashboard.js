/* Live NYC Subway Dashboard Map & Line Filtering */

(function () {
  const { escapeHtml, renderBullet, getLineStyle, attachThemedTileLayer } = window.AOT;

  let dashMap = null;
  let stationLayer = null;
  let vehicleLayer = null;
  let allStations = [];
  let activeLineFilter = '';
  let adaFilter = false;
  let searchFilter = '';

  function renderStationsOnMap() {
    if (!stationLayer) return;
    stationLayer.clearLayers();

    const filtered = allStations.filter((st) => {
      if (activeLineFilter && !(st.lines || []).includes(activeLineFilter)) return false;
      if (adaFilter && st.accessible < 1) return false;
      if (searchFilter && !st.name.toLowerCase().includes(searchFilter)) return false;
      return true;
    });

    const countEl = document.getElementById('map-station-count');
    if (countEl) countEl.textContent = `${filtered.length} stations`;

    filtered.forEach((st) => {
      const primaryLine = activeLineFilter || (st.lines && st.lines[0]) || '';
      const style = getLineStyle(primaryLine);
      const isAda = st.accessible >= 1;

      const marker = L.circleMarker([st.latitude, st.longitude], {
        radius: activeLineFilter ? 6 : 4.5,
        color: isAda ? '#0f9d58' : '#ffffff',
        weight: isAda ? 2 : 1,
        fillColor: style.bg,
        fillOpacity: 0.9,
      });

      const bullets = (st.lines || []).map((l) => renderBullet(l, 'mta-bullet-xs')).join(' ');
      const adaBadge = st.accessible === 1
        ? '<span style="color:#0f9d58;font-weight:700;">♿ ADA Accessible</span>'
        : st.accessible === 2
          ? '<span style="color:#d97706;font-weight:700;">♿ Partially Accessible</span>'
          : '';

      marker.bindPopup(`
        <div style="min-width:170px;">
          <div style="font-weight:700;font-size:14px;margin-bottom:4px;">${escapeHtml(st.name)}</div>
          <div style="margin-bottom:6px;display:flex;flex-wrap:wrap;gap:3px;">${bullets}</div>
          ${adaBadge ? `<div style="font-size:12px;margin-bottom:6px;">${adaBadge}</div>` : ''}
          <a href="/station/${st.id}" style="font-weight:600;">View live departures →</a>
        </div>
      `);
      marker.addTo(stationLayer);
    });
  }

  function refreshLiveTrains() {
    if (!vehicleLayer) return;
    fetch('/api/vehicles')
      .then((r) => r.json())
      .then((data) => {
        vehicleLayer.clearLayers();
        const vehicles = data.vehicles || [];
        const filtered = activeLineFilter
          ? vehicles.filter((v) => v.base_route_id === activeLineFilter || v.route_id === activeLineFilter)
          : vehicles;

        const countEl = document.getElementById('live-train-count');
        if (countEl) countEl.textContent = String(vehicles.length);

        filtered.forEach((v) => {
          const icon = L.divIcon({
            className: 'live-train-dot',
            html: `<div style="width:18px;height:18px;border-radius:50%;background:${escapeHtml(v.color)};color:${escapeHtml(v.text_color)};border:2px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,0.45);display:flex;align-items:center;justify-content:center;font-size:9px;font-weight:800;">${escapeHtml(v.route_id)}</div>`,
            iconSize: [18, 18],
            iconAnchor: [9, 9],
          });
          L.marker([v.latitude, v.longitude], { icon })
            .bindPopup(`<strong>${escapeHtml(v.route_id)} Train</strong><br>${escapeHtml(v.status)} ${escapeHtml(v.station_name)}<br><span style="color:#64748b;">${escapeHtml(v.direction_label)}</span>`)
            .addTo(vehicleLayer);
        });
      })
      .catch(() => {});
  }

  function filterByLine(line) {
    activeLineFilter = activeLineFilter === line ? '' : line;
    const selectEl = document.getElementById('map-line-filter');
    if (selectEl) selectEl.value = activeLineFilter;

    document.querySelectorAll('.line-status-tile').forEach((btn) => {
      btn.classList.toggle('selected', btn.dataset.line === activeLineFilter);
    });

    renderStationsOnMap();
    refreshLiveTrains();

    // Update alerts panel via HTMX
    const alertsPanel = document.getElementById('alerts-panel');
    if (alertsPanel && window.htmx) {
      const url = activeLineFilter ? `/api/alerts?line=${encodeURIComponent(activeLineFilter)}` : '/api/alerts';
      alertsPanel.setAttribute('hx-get', url);
      window.htmx.ajax('GET', url, { target: '#alerts-panel', swap: 'innerHTML' });
    }
  }

  window.dashboardFilterLine = filterByLine;

  document.addEventListener('DOMContentLoaded', () => {
    const mapEl = document.getElementById('dashboard-map');
    if (!mapEl) return;

    dashMap = L.map('dashboard-map', { preferCanvas: true }).setView([40.732, -73.982], 12);
    attachThemedTileLayer(dashMap);
    stationLayer = L.layerGroup().addTo(dashMap);
    vehicleLayer = L.layerGroup().addTo(dashMap);

    fetch('/api/stations')
      .then((r) => r.json())
      .then((data) => {
        allStations = data.stations || [];
        renderStationsOnMap();
      })
      .catch(() => {});

    refreshLiveTrains();
    setInterval(refreshLiveTrains, 25000);

    document.getElementById('map-line-filter')?.addEventListener('change', (e) => {
      activeLineFilter = e.target.value;
      renderStationsOnMap();
      refreshLiveTrains();
    });

    document.getElementById('map-ada-only')?.addEventListener('change', (e) => {
      adaFilter = e.target.checked;
      renderStationsOnMap();
    });

    document.getElementById('map-station-search')?.addEventListener('input', (e) => {
      searchFilter = e.target.value.trim().toLowerCase();
      renderStationsOnMap();
    });

    document.getElementById('show-trains-toggle')?.addEventListener('change', (e) => {
      if (e.target.checked) dashMap.addLayer(vehicleLayer);
      else dashMap.removeLayer(vehicleLayer);
    });
  });
})();
