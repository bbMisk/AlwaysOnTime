/* Favorites management page: watched subway lines, saved stations, and live alerts refresh */

(function () {
  const { escapeHtml, renderBullet, showToast } = window.AOT;

  let watchedLineIds = {};

  function refreshAlertsPanel() {
    const panel = document.getElementById('favorites-alerts-panel');
    if (panel && window.htmx) {
      window.htmx.ajax('GET', '/api/favorites/alerts', { target: '#favorites-alerts-panel', swap: 'innerHTML' });
    }
  }

  function renderFavorites(favorites) {
    watchedLineIds = {};
    const stationFavs = [];

    (favorites || []).forEach((fav) => {
      if (fav.route_id && !fav.station_id) {
        watchedLineIds[fav.route_id] = fav.id;
      } else if (fav.station_id) {
        stationFavs.push(fav);
      }
    });

    // Update watched line toggle buttons
    document.querySelectorAll('.line-toggle-btn').forEach((btn) => {
      const line = btn.dataset.line;
      const isWatched = Boolean(watchedLineIds[line]);
      btn.classList.toggle('watched', isWatched);
      btn.setAttribute('aria-pressed', isWatched ? 'true' : 'false');
    });

    const container = document.getElementById('favorites-list');
    if (!container) return;

    if (stationFavs.length === 0) {
      container.innerHTML = `
        <div class="empty-state">
          <div style="font-size:2.4rem;margin-bottom:0.5rem;">⭐</div>
          <h3 class="card-title">${escapeHtml(container.dataset.emptyTitle || 'No saved stations yet')}</h3>
          <p class="text-sm mt-1">${escapeHtml(container.dataset.emptySub || 'Save stations from any station board or the live map.')}</p>
          <a href="/dashboard" class="btn btn-primary mt-2">${escapeHtml(container.dataset.browseLabel || 'Explore Live Map')} →</a>
        </div>
      `;
      return;
    }

    container.innerHTML = '<div class="favorites-grid">' + stationFavs.map((fav) => {
      const lines = (fav.lines || '').split(',').map((l) => l.trim()).filter(Boolean);
      const bullets = lines.map((l) => renderBullet(l, 'mta-bullet-sm')).join(' ');
      const fromUrl = `/?from=${encodeURIComponent(fav.station_name)}&from_lat=${fav.latitude}&from_lon=${fav.longitude}`;
      return `
        <div class="card" style="display:flex;flex-direction:column;justify-content:space-between;gap:0.85rem;">
          <div>
            <div class="flex justify-between items-center gap-2">
              <h3 class="card-title">${escapeHtml(fav.station_name || 'Unknown Station')}</h3>
              ${fav.accessible ? '<span class="badge badge-success">♿ ADA</span>' : ''}
            </div>
            ${fav.borough ? `<div class="text-xs text-muted mt-1">${escapeHtml(fav.borough)}</div>` : ''}
            <div class="flex flex-wrap gap-1 mt-2">${bullets}</div>
          </div>
          <div class="flex flex-wrap gap-2">
            <a href="/station/${fav.station_id}" class="btn btn-primary btn-sm" style="flex:1;">Live Board</a>
            <a href="${fromUrl}" class="btn btn-outline btn-sm" style="flex:1;">Plan From</a>
            <button type="button" class="btn btn-ghost btn-sm remove-fav-btn" data-id="${fav.id}" style="color:var(--danger);">Remove</button>
          </div>
        </div>
      `;
    }).join('') + '</div>';

    container.querySelectorAll('.remove-fav-btn').forEach((btn) => {
      btn.addEventListener('click', () => removeFavorite(parseInt(btn.dataset.id, 10)));
    });
  }

  async function loadFavorites() {
    try {
      const resp = await fetch('/api/favorites');
      const data = await resp.json();
      renderFavorites(data.favorites || []);
    } catch (err) {
      showToast('Could not load favorites.', 'error');
    }
  }

  async function toggleLineWatch(line) {
    try {
      if (watchedLineIds[line]) {
        await fetch(`/api/favorites/${watchedLineIds[line]}`, { method: 'DELETE' });
      } else {
        await fetch('/api/favorites', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ route_id: line }),
        });
      }
      await loadFavorites();
      refreshAlertsPanel();
    } catch (err) {
      showToast('Could not update watched line.', 'error');
    }
  }

  async function removeFavorite(id) {
    try {
      const resp = await fetch(`/api/favorites/${id}`, { method: 'DELETE' });
      if (!resp.ok) throw new Error('Failed to remove favorite');
      await loadFavorites();
      refreshAlertsPanel();
      showToast('Removed from favorites.', 'info');
    } catch (err) {
      showToast(err.message, 'error');
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('.line-toggle-btn').forEach((btn) => {
      btn.addEventListener('click', () => toggleLineWatch(btn.dataset.line));
    });
    loadFavorites();
  });
})();
