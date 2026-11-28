/* Route Planner UI: autocomplete, live multi-strategy cards, interactive multi-leg Leaflet map */

(function () {
  const { escapeHtml, renderBullet, getLineStyle, attachThemedTileLayer, showToast } = window.AOT;

  let currentPlan = null;
  let selectedRouteIdx = 0;
  let refreshTimer = null;
  let routeMap = null;
  let routeLayerGroup = null;
  let gpsWatchId = null;
  let gpsMarker = null;

  const searchTimers = {};
  const suggestionsState = { origin: [], destination: [] };
  const activeSuggestionIdx = { origin: -1, destination: -1 };

  function getInput(field) {
    return document.getElementById(field);
  }

  function clearStoredCoords(field) {
    const el = getInput(field);
    if (!el) return;
    delete el.dataset.lat;
    delete el.dataset.lon;
    delete el.dataset.label;
  }

  function setStoredLocation(field, label, lat, lon) {
    const el = getInput(field);
    if (!el) return;
    el.value = label;
    el.dataset.lat = String(lat);
    el.dataset.lon = String(lon);
    el.dataset.label = label;
    hideSuggestions(field);
  }

  function hideSuggestions(field) {
    const dd = document.getElementById(`${field}-suggestions`);
    if (dd) dd.style.display = 'none';
    activeSuggestionIdx[field] = -1;
  }

  function renderSuggestions(field, items) {
    suggestionsState[field] = items || [];
    activeSuggestionIdx[field] = -1;
    const dd = document.getElementById(`${field}-suggestions`);
    if (!dd) return;

    if (!items || items.length === 0) {
      dd.style.display = 'none';
      dd.innerHTML = '';
      return;
    }

    dd.innerHTML = '';
    items.forEach((item, idx) => {
      const row = document.createElement('div');
      row.className = 'suggestion-item';
      row.dataset.index = String(idx);

      const icon = item.type === 'station' ? '🚇' : item.type === 'landmark' ? '⭐' : '📍';
      const linesHtml = (item.lines || []).slice(0, 5).map((l) => renderBullet(l, 'mta-bullet-xs')).join('');

      row.innerHTML = `
        <div style="min-width:0;flex:1;">
          <div class="suggestion-name">${icon} ${escapeHtml(item.name || item.display_name)}</div>
          <div class="suggestion-details">${escapeHtml(item.address || '')}</div>
        </div>
        ${linesHtml ? `<div class="suggestion-lines">${linesHtml}</div>` : ''}
      `;
      row.addEventListener('mousedown', (e) => {
        e.preventDefault();
        setStoredLocation(field, item.display_name, item.latitude, item.longitude);
      });
      dd.appendChild(row);
    });

    dd.style.display = 'block';
  }

  function handleAutocompleteInput(field) {
    clearStoredCoords(field);
    const val = getInput(field).value.trim();
    clearTimeout(searchTimers[field]);

    if (val.length < 2) {
      hideSuggestions(field);
      return;
    }

    searchTimers[field] = setTimeout(() => {
      fetch(`/api/route/search?q=${encodeURIComponent(val)}`)
        .then((r) => r.json())
        .then((data) => renderSuggestions(field, data.results || []))
        .catch(() => {});
    }, 220);
  }

  function handleAutocompleteKeydown(field, event) {
    const items = suggestionsState[field] || [];
    const dd = document.getElementById(`${field}-suggestions`);
    if (!dd || dd.style.display === 'none' || items.length === 0) return;

    if (event.key === 'ArrowDown') {
      event.preventDefault();
      activeSuggestionIdx[field] = (activeSuggestionIdx[field] + 1) % items.length;
      highlightSuggestion(field);
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      activeSuggestionIdx[field] = (activeSuggestionIdx[field] - 1 + items.length) % items.length;
      highlightSuggestion(field);
    } else if (event.key === 'Enter' && activeSuggestionIdx[field] >= 0) {
      event.preventDefault();
      const chosen = items[activeSuggestionIdx[field]];
      setStoredLocation(field, chosen.display_name, chosen.latitude, chosen.longitude);
    } else if (event.key === 'Escape') {
      hideSuggestions(field);
    }
  }

  function highlightSuggestion(field) {
    const dd = document.getElementById(`${field}-suggestions`);
    if (!dd) return;
    dd.querySelectorAll('.suggestion-item').forEach((el, idx) => {
      el.classList.toggle('active', idx === activeSuggestionIdx[field]);
    });
  }

  function useCurrentLocation(field, btnEl) {
    if (!navigator.geolocation) {
      showToast('Geolocation is not supported by your browser.', 'error');
      return;
    }
    const origHtml = btnEl.innerHTML;
    btnEl.disabled = true;
    btnEl.innerHTML = '<span class="spinner"></span>';

    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const lat = pos.coords.latitude;
        const lon = pos.coords.longitude;
        fetch(`/api/route/reverse?lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lon)}`)
          .then((r) => r.json())
          .then((data) => {
            setStoredLocation(field, data.display_name || `${lat.toFixed(4)}, ${lon.toFixed(4)}`, lat, lon);
          })
          .catch(() => {
            setStoredLocation(field, `${lat.toFixed(4)}, ${lon.toFixed(4)}`, lat, lon);
          })
          .finally(() => {
            btnEl.disabled = false;
            btnEl.innerHTML = origHtml;
          });
      },
      () => {
        showToast('Unable to read your GPS location. Please enter a NYC address or station.', 'error');
        btnEl.disabled = false;
        btnEl.innerHTML = origHtml;
      },
      { enableHighAccuracy: true, timeout: 8000 }
    );
  }

  function swapEndpoints() {
    const o = getInput('origin');
    const d = getInput('destination');
    const tmpVal = o.value;
    const tmpLat = o.dataset.lat;
    const tmpLon = o.dataset.lon;
    const tmpLbl = o.dataset.label;

    o.value = d.value;
    if (d.dataset.lat) { o.dataset.lat = d.dataset.lat; o.dataset.lon = d.dataset.lon; o.dataset.label = d.dataset.label || d.value; }
    else clearStoredCoords('origin');

    d.value = tmpVal;
    if (tmpLat) { d.dataset.lat = tmpLat; d.dataset.lon = tmpLon; d.dataset.label = tmpLbl || tmpVal; }
    else clearStoredCoords('destination');
  }

  function buildPlanPayload() {
    const o = getInput('origin');
    const d = getInput('destination');
    const ada = document.getElementById('accessible-only')?.checked || false;

    const payload = {
      origin: o.value.trim(),
      destination: d.value.trim(),
      accessible_only: ada,
    };
    if (o.dataset.lat && o.dataset.lon) {
      payload.origin_lat = parseFloat(o.dataset.lat);
      payload.origin_lon = parseFloat(o.dataset.lon);
      payload.origin_label = o.dataset.label || o.value.trim();
    }
    if (d.dataset.lat && d.dataset.lon) {
      payload.dest_lat = parseFloat(d.dataset.lat);
      payload.dest_lon = parseFloat(d.dataset.lon);
      payload.dest_label = d.dataset.label || d.value.trim();
    }
    return payload;
  }

  async function submitPlan(event, silent = false) {
    if (event) event.preventDefault();
    const payload = buildPlanPayload();
    if (!payload.origin || !payload.destination) return;

    const submitBtn = document.getElementById('plan-submit-btn');
    const origText = submitBtn ? submitBtn.innerHTML : '';
    if (submitBtn && !silent) {
      submitBtn.disabled = true;
      submitBtn.innerHTML = '<span class="spinner spinner-white"></span> Finding reliable routes…';
    }

    try {
      const resp = await fetch('/api/route/plan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await resp.json();
      if (!resp.ok || data.error) {
        throw new Error(data.error || `Request failed (${resp.status})`);
      }

      currentPlan = data;
      renderRouteResults(data, !silent);

      // Keep modal in sync if currently open
      const modal = document.getElementById('route-map-modal');
      if (silent && modal && modal.classList.contains('open') && data.routes[selectedRouteIdx]) {
        renderModalSteps(data.routes[selectedRouteIdx]);
      }

      clearInterval(refreshTimer);
      refreshTimer = setInterval(() => submitPlan(null, true), 30000);
    } catch (err) {
      if (!silent) {
        showToast(err.message || 'Could not plan route.', 'error');
      }
    } finally {
      if (submitBtn && !silent) {
        submitBtn.disabled = false;
        submitBtn.innerHTML = origText;
      }
    }
  }

  function strategyBadgeHtml(label) {
    const lower = label.toLowerCase();
    if (lower.includes('safest')) return `<span class="badge badge-success">🛡️ ${escapeHtml(label)}</span>`;
    if (lower.includes('fastest')) return `<span class="badge badge-warning">⚡ ${escapeHtml(label)}</span>`;
    if (lower.includes('walking')) return `<span class="badge badge-info">🚶 ${escapeHtml(label)}</span>`;
    if (lower.includes('contingency')) return `<span class="badge badge-danger">🔄 ${escapeHtml(label)}</span>`;
    return `<span class="badge badge-neutral">🚇 ${escapeHtml(label)}</span>`;
  }

  function reliabilityClass(score) {
    if (score >= 82) return 'reliability-high';
    if (score >= 65) return 'reliability-med';
    return 'reliability-low';
  }

  function catchabilityBadge(catchInfo) {
    if (!catchInfo) return '';
    const map = {
      comfortable: 'badge-success',
      brisk: 'badge-info',
      tight: 'badge-warning',
      risk: 'badge-danger',
      estimated: 'badge-neutral',
    };
    const cls = map[catchInfo.status] || 'badge-neutral';
    return `<span class="badge ${cls}">${escapeHtml(catchInfo.label)}</span>`;
  }

  function renderRouteResults(plan, shouldScroll) {
    const section = document.getElementById('route-results');
    const container = document.getElementById('route-info');
    if (!section || !container) return;

    section.style.display = 'block';

    let headerHtml = `
      <div class="results-header">
        <div class="results-trip-summary">
          <strong>${escapeHtml(plan.origin.display_name)}</strong>
          <span class="text-muted"> → </span>
          <strong>${escapeHtml(plan.destination.display_name)}</strong>
          ${plan.accessible_only ? ' <span class="badge badge-info">♿ ADA Only</span>' : ''}
        </div>
        <div class="flex items-center gap-2 text-xs text-muted">
          <span>Updated ${escapeHtml(plan.generated_at || '')}</span>
          <button type="button" class="btn btn-outline btn-sm" id="manual-refresh-btn">↻ Refresh</button>
        </div>
      </div>
    `;

    if (plan.direct_walk_hint) {
      headerHtml += `
        <div class="card mb-2" style="padding:0.8rem 1rem;background:var(--info-soft);border-color:var(--info);">
          <span class="text-sm"><strong>🚶 Short distance:</strong> Walking directly takes about <strong>${plan.direct_walk_hint.duration_min} min</strong> (${plan.direct_walk_hint.distance_km} km).</span>
        </div>
      `;
    }

    const cardsHtml = (plan.routes || []).map((route, idx) => {
      const badges = (route.strategy_badges && route.strategy_badges.length ? route.strategy_badges : [route.strategy_name])
        .map(strategyBadgeHtml)
        .join('');

      const primary = route.trains && route.trains[0];
      const backup = route.trains && route.trains[1];
      const relCls = reliabilityClass(route.reliability_score);
      const relReason = (route.reliability_reasons || [])[0] || '';

      const transferBadge = route.transfer_count === 0
        ? '<span class="badge badge-success">Direct</span>'
        : `<span class="badge badge-neutral">${route.transfer_count} ${route.transfer_count === 1 ? 'Transfer' : 'Transfers'}</span>`;

      // Multi-leg visual ribbon
      const ribbonParts = [];
      ribbonParts.push(`<span class="text-muted">🚶 ${route.origin_station.walk_time}m</span>`);
      (route.segments || []).forEach((seg, sIdx) => {
        ribbonParts.push('<span class="ribbon-arrow">→</span>');
        const altBullets = (seg.alternative_lines || []).slice(0, 2).map((l) => renderBullet(l, 'mta-bullet-xs')).join('');
        ribbonParts.push(`
          <span class="ribbon-leg">
            ${renderBullet(seg.line, 'mta-bullet-xs')}${altBullets}
            <span>${escapeHtml(seg.from_station)} → ${escapeHtml(seg.to_station)}</span>
            <span class="ribbon-stops">(${seg.stop_count} ${seg.stop_count === 1 ? 'stop' : 'stops'})</span>
          </span>
        `);
        if (sIdx < route.segments.length - 1) {
          ribbonParts.push('<span class="badge badge-neutral">⇄ Transfer</span>');
        }
      });
      ribbonParts.push('<span class="ribbon-arrow">→</span>');
      ribbonParts.push(`<span class="text-muted">🚶 ${route.destination_station.walk_time}m</span>`);

      // Delay & elevator alert strips
      let alertsHtml = '';
      if (route.delays && route.delays.length > 0) {
        const severe = route.delays.some((d) => d.category === 'SUSPENDED');
        const summary = [...new Set(route.delays.map((d) => `Line ${d.line}: ${d.status}`))].join(' • ');
        alertsHtml += `<div class="route-alert-strip ${severe ? 'severe' : ''}">⚠️ ${escapeHtml(summary)}</div>`;
      }
      if (route.elevator_alerts && route.elevator_alerts.length > 0) {
        const elevText = route.elevator_alerts.map((e) => `${e.station} (${e.equipment})`).join(', ');
        alertsHtml += `<div class="route-alert-strip">♿ Elevator outage reported: ${escapeHtml(elevText)}</div>`;
      }

      const trainHero = primary
        ? `
          <div class="route-train-primary">
            ${renderBullet(primary.route_id, 'mta-bullet-lg')}
            <div>
              <div>
                <span class="countdown-value">${primary.minutes_away}</span>
                <span class="countdown-unit">min</span>
                ${primary.estimated ? '<span class="badge badge-neutral" style="margin-left:6px;">Est</span>' : '<span class="badge badge-success" style="margin-left:6px;">Live</span>'}
              </div>
              <div class="text-sm text-muted">
                ${escapeHtml(primary.direction_label || '')} • Departs <strong>${escapeHtml(primary.arrival_time)}</strong>
              </div>
            </div>
          </div>
        `
        : `<div class="text-sm text-muted">No upcoming live departures</div>`;

      const backupFooter = backup
        ? `
          <div class="backup-chip">
            <span class="text-xs" style="font-weight:700;text-transform:uppercase;">Backup:</span>
            ${renderBullet(backup.route_id, 'mta-bullet-xs')}
            <strong>${backup.minutes_away} min</strong>
            <span class="text-muted">(${escapeHtml(backup.arrival_time)})</span>
          </div>
        `
        : `<div class="text-xs text-muted">Avg headway ~${route.train_frequency.avg_gap} min</div>`;

      return `
        <article class="route-card" data-route-index="${idx}" tabindex="0" role="button" aria-label="View route map and steps">
          <div class="route-card-top">
            <div class="strategy-badges">
              ${badges}
              ${transferBadge}
              ${catchabilityBadge(route.catchability)}
            </div>
            <div class="reliability-pill ${relCls}" title="${escapeHtml(relReason)}">
              <span>${route.reliability_score}/100</span>
              <span class="hide-mobile" style="font-family:var(--font-sans);font-weight:600;">Reliability</span>
            </div>
          </div>

          <div class="route-card-main">
            <div class="route-hero-row">
              ${trainHero}
              <div class="route-total-col">
                <div class="route-total-min">${route.total_time.total} <span class="text-sm text-muted" style="font-weight:600;">min total</span></div>
                <div class="route-breakdown">
                  ${route.total_time.walking}m walk · ${route.total_time.wait}m wait · ${route.total_time.subway}m ride
                </div>
              </div>
            </div>

            <div class="route-ribbon">${ribbonParts.join('')}</div>
            ${alertsHtml}
          </div>

          <div class="route-card-footer">
            ${backupFooter}
            <div class="flex items-center gap-2">
              <span class="text-xs text-muted hide-mobile">${escapeHtml(relReason)}</span>
              <span class="btn btn-outline btn-sm">View Map &amp; Steps →</span>
            </div>
          </div>
        </article>
      `;
    }).join('');

    container.innerHTML = headerHtml + cardsHtml;

    document.getElementById('manual-refresh-btn')?.addEventListener('click', () => submitPlan(null, false));
    container.querySelectorAll('.route-card').forEach((card) => {
      const idx = parseInt(card.dataset.routeIndex, 10);
      card.addEventListener('click', () => openRouteModal(idx));
      card.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          openRouteModal(idx);
        }
      });
    });

    if (shouldScroll) {
      section.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  function ensureModalExists() {
    let modal = document.getElementById('route-map-modal');
    if (modal) return modal;

    modal = document.createElement('div');
    modal.id = 'route-map-modal';
    modal.className = 'modal-backdrop';
    modal.innerHTML = `
      <div class="modal-shell" role="dialog" aria-modal="true" aria-labelledby="modal-route-title">
        <div class="modal-header">
          <div>
            <h2 id="modal-route-title" class="card-title">Route Details &amp; Map</h2>
            <div id="modal-route-subtitle" class="text-xs text-muted"></div>
          </div>
          <div class="flex items-center gap-2">
            <button type="button" class="btn btn-outline btn-sm" id="modal-gps-btn">📍 Track Me</button>
            <button type="button" class="btn btn-outline btn-sm" id="modal-close-btn">✕ Close</button>
          </div>
        </div>
        <div class="modal-body-split">
          <div id="route-steps-panel" class="modal-steps-pane"></div>
          <div class="modal-map-pane">
            <div id="route-map-modal-container"></div>
          </div>
        </div>
      </div>
    `;
    modal.addEventListener('click', (e) => {
      if (e.target === modal) closeRouteModal();
    });
    document.body.appendChild(modal);

    document.getElementById('modal-close-btn').addEventListener('click', closeRouteModal);
    document.getElementById('modal-gps-btn').addEventListener('click', toggleGpsTracking);
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && modal.classList.contains('open')) closeRouteModal();
    });
    return modal;
  }

  function renderModalSteps(route) {
    const panel = document.getElementById('route-steps-panel');
    const title = document.getElementById('modal-route-title');
    const sub = document.getElementById('modal-route-subtitle');
    if (!panel) return;

    title.textContent = `${route.strategy_name} — ${route.total_time.total} min total`;
    sub.textContent = `Reliability ${route.reliability_score}/100 • ${(route.reliability_reasons || []).join(' • ')}`;

    let html = '';

    // Step 1: Walk to origin entrance
    html += `
      <div class="step-card clickable" data-focus="origin">
        <div style="font-size:1.35rem;">🚶</div>
        <div style="flex:1;min-width:0;">
          <div style="font-weight:700;">Walk to <a href="/station/${route.origin_station.id}" target="_blank" rel="noopener">${escapeHtml(route.origin_station.name)}</a></div>
          <div class="text-sm text-muted">${route.origin_station.walk_time} min (${route.origin_station.walk_distance} km) • ${escapeHtml(route.origin_station.entrance_description)}</div>
          <div class="text-xs" style="color:var(--primary);margin-top:3px;font-weight:600;">Click to zoom walking path</div>
        </div>
      </div>
    `;

    // Subway segments
    (route.segments || []).forEach((seg, idx) => {
      if (idx > 0) {
        html += `
          <div class="step-card" style="background:var(--warning-soft);border-color:var(--warning);">
            <div style="font-size:1.2rem;">⇄</div>
            <div>
              <div style="font-weight:700;">Transfer at ${escapeHtml(seg.from_station)}</div>
              <div class="text-xs text-muted">~${seg.transfer_min || 3} min transfer to ${escapeHtml(seg.line)} train</div>
            </div>
          </div>
        `;
      }

      const primary = idx === 0 && route.trains && route.trains[0];
      const stopsHtml = (seg.stops || []).map((st, sIdx) => {
        const isEdge = sIdx === 0 || sIdx === seg.stops.length - 1;
        return `
          <div class="flex items-center gap-2">
            <span style="width:7px;height:7px;border-radius:50%;background:${isEdge ? seg.color : 'var(--border-strong)'};display:inline-block;"></span>
            <a href="/station/${st.id}" style="color:${isEdge ? 'var(--text-main)' : 'var(--text-secondary)'};font-weight:${isEdge ? '600' : '400'};">${escapeHtml(st.name)}</a>
          </div>
        `;
      }).join('');

      const altText = seg.alternative_lines && seg.alternative_lines.length
        ? ` (or ${seg.alternative_lines.join(', ')})`
        : '';

      html += `
        <div class="step-card clickable" data-focus="segment-${idx}">
          ${renderBullet(seg.line)}
          <div style="flex:1;min-width:0;">
            <div style="font-weight:700;">Take ${escapeHtml(seg.line)} train${escapeHtml(altText)} → ${escapeHtml(seg.to_station)}</div>
            <div class="text-xs text-muted">${escapeHtml(seg.direction_label || '')} • ${seg.duration_min} min (${seg.stop_count} ${seg.stop_count === 1 ? 'stop' : 'stops'})</div>
            ${primary ? `<div class="mt-1"><span class="badge badge-success">Departs in ${primary.minutes_away} min (${escapeHtml(primary.arrival_time)})</span></div>` : ''}
            <details class="mt-1">
              <summary class="text-xs" style="cursor:pointer;color:var(--primary);font-weight:600;">Show all ${seg.stops.length} stops</summary>
              <div class="step-stops-list">${stopsHtml}</div>
            </details>
          </div>
        </div>
      `;
    });

    // Final walk to destination
    html += `
      <div class="step-card clickable" data-focus="destination">
        <div style="font-size:1.35rem;">🎯</div>
        <div style="flex:1;min-width:0;">
          <div style="font-weight:700;">Walk to destination</div>
          <div class="text-sm text-muted">Exit ${escapeHtml(route.destination_station.name)} (${escapeHtml(route.destination_station.entrance_description)})</div>
          <div class="text-sm text-muted">${route.destination_station.walk_time} min (${route.destination_station.walk_distance} km)</div>
        </div>
      </div>
    `;

    // Active alerts details
    if (route.delays && route.delays.length > 0) {
      html += '<div class="mt-2"><div class="field-label">Active MTA Alerts on This Route</div>';
      route.delays.forEach((d) => {
        html += `
          <div class="alert-item alert-${escapeHtml(d.severity || 'warning')} mt-1">
            <div class="alert-item-header">${renderBullet(d.line, 'mta-bullet-xs')} <strong>${escapeHtml(d.status)}</strong></div>
            <div class="alert-item-body">${escapeHtml(d.alert?.header || '')}</div>
          </div>
        `;
      });
      html += '</div>';
    }

    panel.innerHTML = html;

    panel.querySelectorAll('[data-focus]').forEach((el) => {
      el.addEventListener('click', (e) => {
        if (e.target.tagName === 'A' || e.target.tagName === 'SUMMARY') return;
        focusMapSegment(el.dataset.focus, route);
      });
    });
  }

  function renderModalMap(plan, route) {
    if (!routeMap) {
      routeMap = L.map('route-map-modal-container').setView([40.73, -73.99], 13);
      attachThemedTileLayer(routeMap);
      routeLayerGroup = L.layerGroup().addTo(routeMap);
    }
    routeLayerGroup.clearLayers();

    const bounds = [];

    // Origin marker
    const origCoords = plan.origin.coordinates;
    L.circleMarker(origCoords, { radius: 9, color: '#ffffff', weight: 3, fillColor: '#0f9d58', fillOpacity: 1 })
      .bindPopup(`<strong>Origin</strong><br>${escapeHtml(plan.origin.display_name)}`)
      .addTo(routeLayerGroup);
    bounds.push(origCoords);

    // Walk to origin station entrance
    const walkToPts = route.origin_station.walk_route && route.origin_station.walk_route.length >= 2
      ? route.origin_station.walk_route
      : [origCoords, route.origin_station.entrance_coordinates || route.origin_station.coordinates];
    L.polyline(walkToPts, { color: '#0f9d58', weight: 4, opacity: 0.9, dashArray: '6, 8' }).addTo(routeLayerGroup);
    walkToPts.forEach((pt) => bounds.push(pt));

    // Each subway leg in its TRUE official MTA color
    (route.segments || []).forEach((seg, segIdx) => {
      const style = getLineStyle(seg.line);
      if (seg.coordinates && seg.coordinates.length >= 2) {
        L.polyline(seg.coordinates, { color: style.bg, weight: 6, opacity: 0.92 }).addTo(routeLayerGroup);
        seg.coordinates.forEach((pt) => bounds.push(pt));
      }

      (seg.stops || []).forEach((st, stIdx) => {
        const isFirstOrLast = stIdx === 0 || stIdx === seg.stops.length - 1;
        const isTransfer = segIdx > 0 && stIdx === 0;
        const marker = isTransfer
          ? L.circleMarker(st.coordinates, { radius: 8, color: '#111827', weight: 3, fillColor: '#ffffff', fillOpacity: 1 })
          : L.circleMarker(st.coordinates, {
              radius: isFirstOrLast ? 7 : 4,
              color: '#ffffff',
              weight: isFirstOrLast ? 2.5 : 1.5,
              fillColor: style.bg,
              fillOpacity: 1,
            });
        marker.bindPopup(`<strong>${escapeHtml(st.name)}</strong><br>Line ${escapeHtml(seg.line)}<br><a href="/station/${st.id}">Live departures →</a>`);
        marker.addTo(routeLayerGroup);
      });
    });

    // Walk from destination station entrance
    const destCoords = plan.destination.coordinates;
    const walkFromPts = route.destination_station.walk_route && route.destination_station.walk_route.length >= 2
      ? route.destination_station.walk_route
      : [route.destination_station.entrance_coordinates || route.destination_station.coordinates, destCoords];
    L.polyline(walkFromPts, { color: '#0f9d58', weight: 4, opacity: 0.9, dashArray: '6, 8' }).addTo(routeLayerGroup);
    walkFromPts.forEach((pt) => bounds.push(pt));

    // Destination marker
    L.circleMarker(destCoords, { radius: 9, color: '#ffffff', weight: 3, fillColor: '#dc2626', fillOpacity: 1 })
      .bindPopup(`<strong>Destination</strong><br>${escapeHtml(plan.destination.display_name)}`)
      .addTo(routeLayerGroup);
    bounds.push(destCoords);

    if (bounds.length > 0) {
      routeMap.fitBounds(L.latLngBounds(bounds), { padding: [45, 45] });
    }
  }

  function focusMapSegment(focusKey, route) {
    if (!routeMap || !currentPlan) return;
    let pts = [];
    if (focusKey === 'origin') {
      pts = route.origin_station.walk_route || [currentPlan.origin.coordinates, route.origin_station.coordinates];
    } else if (focusKey === 'destination') {
      pts = route.destination_station.walk_route || [route.destination_station.coordinates, currentPlan.destination.coordinates];
    } else if (focusKey.startsWith('segment-')) {
      const idx = parseInt(focusKey.split('-')[1], 10);
      pts = (route.segments[idx] && route.segments[idx].coordinates) || [];
    }
    if (pts.length > 0) {
      routeMap.fitBounds(L.latLngBounds(pts), { padding: [55, 55], maxZoom: 17 });
    }
  }

  function openRouteModal(routeIdx) {
    if (!currentPlan || !currentPlan.routes[routeIdx]) return;
    selectedRouteIdx = routeIdx;
    const route = currentPlan.routes[routeIdx];
    const modal = ensureModalExists();
    renderModalSteps(route);
    modal.classList.add('open');

    setTimeout(() => {
      renderModalMap(currentPlan, route);
      if (routeMap) routeMap.invalidateSize();
    }, 60);
  }

  function closeRouteModal() {
    const modal = document.getElementById('route-map-modal');
    if (modal) modal.classList.remove('open');
    stopGpsTracking();
  }

  function toggleGpsTracking() {
    if (gpsWatchId !== null) {
      stopGpsTracking();
      return;
    }
    if (!navigator.geolocation || !routeMap) {
      showToast('GPS tracking is unavailable in this browser.', 'error');
      return;
    }
    const btn = document.getElementById('modal-gps-btn');
    if (btn) btn.textContent = '⏹ Stop GPS';

    gpsWatchId = navigator.geolocation.watchPosition(
      (pos) => {
        const coords = [pos.coords.latitude, pos.coords.longitude];
        if (!gpsMarker) {
          gpsMarker = L.circleMarker(coords, {
            radius: 8,
            color: '#ffffff',
            weight: 3,
            fillColor: '#2563eb',
            fillOpacity: 1,
          }).addTo(routeMap);
        } else {
          gpsMarker.setLatLng(coords);
        }
        gpsMarker.bindPopup(`Your location (±${Math.round(pos.coords.accuracy)}m)`);
      },
      () => {
        showToast('Could not track GPS position.', 'error');
        stopGpsTracking();
      },
      { enableHighAccuracy: true, timeout: 8000 }
    );
  }

  function stopGpsTracking() {
    if (gpsWatchId !== null) {
      navigator.geolocation.clearWatch(gpsWatchId);
      gpsWatchId = null;
    }
    if (gpsMarker && routeMap) {
      routeMap.removeLayer(gpsMarker);
      gpsMarker = null;
    }
    const btn = document.getElementById('modal-gps-btn');
    if (btn) btn.textContent = '📍 Track Me';
  }

  document.addEventListener('DOMContentLoaded', () => {
    const form = document.getElementById('route-form');
    if (!form) return;

    form.addEventListener('submit', (e) => submitPlan(e, false));

    ['origin', 'destination'].forEach((field) => {
      const input = getInput(field);
      if (!input) return;
      input.addEventListener('input', () => handleAutocompleteInput(field));
      input.addEventListener('keydown', (e) => handleAutocompleteKeydown(field, e));
      input.addEventListener('blur', () => setTimeout(() => hideSuggestions(field), 180));
    });

    document.getElementById('swap-btn')?.addEventListener('click', swapEndpoints);
    document.getElementById('origin-gps-btn')?.addEventListener('click', function () { useCurrentLocation('origin', this); });
    document.getElementById('dest-gps-btn')?.addEventListener('click', function () { useCurrentLocation('destination', this); });

    // Quick sample trip buttons
    document.querySelectorAll('.quick-trip-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        setStoredLocation('origin', btn.dataset.fromLabel, btn.dataset.fromLat, btn.dataset.fromLon);
        setStoredLocation('destination', btn.dataset.toLabel, btn.dataset.toLat, btn.dataset.toLon);
        submitPlan(null, false);
      });
    });

    // Support URL pre-fill (?from=...&from_lat=...&from_lon=... or ?to=...)
    const params = new URLSearchParams(window.location.search);
    if (params.get('from')) {
      const lat = params.get('from_lat');
      const lon = params.get('from_lon');
      if (lat && lon) setStoredLocation('origin', params.get('from'), lat, lon);
      else getInput('origin').value = params.get('from');
    }
    if (params.get('to')) {
      const lat = params.get('to_lat');
      const lon = params.get('to_lon');
      if (lat && lon) setStoredLocation('destination', params.get('to'), lat, lon);
      else getInput('destination').value = params.get('to');
    }
  });
})();
