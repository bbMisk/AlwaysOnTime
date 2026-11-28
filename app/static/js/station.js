/* Station detail page: favorites toggle and official entrance mini-map */

(function () {
  const { escapeHtml, attachThemedTileLayer, showToast } = window.AOT;

  let currentFavoriteId = null;

  function updateFavButton(btn, isSaved) {
    if (!btn) return;
    btn.dataset.saved = isSaved ? '1' : '0';
    btn.classList.toggle('btn-success', isSaved);
    btn.classList.toggle('btn-outline', !isSaved);
    const labelEl = document.getElementById('favorite-btn-label');
    if (labelEl) {
      labelEl.textContent = isSaved ? `★ ${btn.dataset.savedLabel}` : `☆ ${btn.dataset.addLabel}`;
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    const btn = document.getElementById('favorite-btn');
    if (btn) {
      const stationId = parseInt(btn.dataset.stationId, 10);
      fetch('/api/favorites')
        .then((r) => r.json())
        .then((data) => {
          const match = (data.favorites || []).find((f) => f.station_id === stationId);
          if (match) {
            currentFavoriteId = match.id;
            updateFavButton(btn, true);
          }
        })
        .catch(() => {});

      btn.addEventListener('click', async () => {
        btn.disabled = true;
        try {
          if (currentFavoriteId !== null) {
            const resp = await fetch(`/api/favorites/${currentFavoriteId}`, { method: 'DELETE' });
            if (!resp.ok) throw new Error('Could not remove station');
            currentFavoriteId = null;
            updateFavButton(btn, false);
            showToast('Removed station from favorites.', 'info');
          } else {
            const resp = await fetch('/api/favorites', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ station_id: stationId }),
            });
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.error || 'Could not save station');
            currentFavoriteId = data.id;
            updateFavButton(btn, true);
            showToast('Saved station to favorites!', 'success');
          }
        } catch (err) {
          showToast(err.message, 'error');
        } finally {
          btn.disabled = false;
        }
      });
    }

    // Mini station entrance map
    const mapEl = document.getElementById('station-mini-map');
    if (mapEl && window.STATION_MAP_DATA) {
      const d = window.STATION_MAP_DATA;
      const map = L.map('station-mini-map').setView([d.lat, d.lon], 16);
      attachThemedTileLayer(map);

      L.circleMarker([d.lat, d.lon], {
        radius: 9,
        color: '#ffffff',
        weight: 3,
        fillColor: '#0052cc',
        fillOpacity: 1,
      }).bindPopup(`<strong>${escapeHtml(d.name)}</strong>`).addTo(map);

      (d.entrances || []).forEach((ent) => {
        const isElev = ent.accessible === 1;
        L.circleMarker([ent.latitude, ent.longitude], {
          radius: 6,
          color: '#ffffff',
          weight: 2,
          fillColor: isElev ? '#0f9d58' : '#64748b',
          fillOpacity: 0.95,
        }).bindPopup(`<strong>${isElev ? '♿ ' : ''}${escapeHtml(ent.description)}</strong>`).addTo(map);
      });
    }
  });
})();
