/* Shared client utilities: theme, Leaflet basemaps, MTA line colors, XSS-safe escaping, toasts */

(function () {
  const MTA_LINE_COLORS = {
    '1': ['#EE352E', '#FFFFFF'], '2': ['#EE352E', '#FFFFFF'], '3': ['#EE352E', '#FFFFFF'],
    '4': ['#00933C', '#FFFFFF'], '5': ['#00933C', '#FFFFFF'], '6': ['#00933C', '#FFFFFF'], '6X': ['#00933C', '#FFFFFF'],
    '7': ['#B933AD', '#FFFFFF'], '7X': ['#B933AD', '#FFFFFF'],
    'A': ['#0039A6', '#FFFFFF'], 'C': ['#0039A6', '#FFFFFF'], 'E': ['#0039A6', '#FFFFFF'],
    'B': ['#FF6319', '#FFFFFF'], 'D': ['#FF6319', '#FFFFFF'], 'F': ['#FF6319', '#FFFFFF'], 'FX': ['#FF6319', '#FFFFFF'], 'M': ['#FF6319', '#FFFFFF'],
    'G': ['#6CBE45', '#FFFFFF'],
    'J': ['#996633', '#FFFFFF'], 'Z': ['#996633', '#FFFFFF'],
    'L': ['#A7A9AC', '#FFFFFF'],
    'N': ['#FCCC0A', '#111827'], 'Q': ['#FCCC0A', '#111827'], 'R': ['#FCCC0A', '#111827'], 'W': ['#FCCC0A', '#111827'],
    'S': ['#808183', '#FFFFFF'], 'GS': ['#808183', '#FFFFFF'], 'FS': ['#808183', '#FFFFFF'], 'H': ['#808183', '#FFFFFF'],
    'SI': ['#0039A6', '#FFFFFF'], 'SIR': ['#0039A6', '#FFFFFF'],
  };

  const OSM_TILE_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';

  function escapeHtml(str) {
    if (str === null || str === undefined) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function getLineStyle(routeId) {
    const key = String(routeId || '').trim().toUpperCase();
    const pair = MTA_LINE_COLORS[key] || MTA_LINE_COLORS[key.charAt(0)] || ['#808183', '#FFFFFF'];
    return { bg: pair[0], fg: pair[1] };
  }

  function renderBullet(routeId, sizeClass = '') {
    const label = escapeHtml(routeId || '?');
    const style = getLineStyle(routeId);
    const cls = sizeClass ? `mta-bullet ${sizeClass}` : 'mta-bullet';
    return `<span class="${cls}" style="background:${style.bg};color:${style.fg}">${label}</span>`;
  }

  function getTheme() {
    return document.documentElement.getAttribute('data-theme') || 'light';
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem('theme', theme);
    const icon = document.getElementById('theme-icon');
    const text = document.getElementById('theme-text');
    if (icon) icon.textContent = theme === 'dark' ? '☀️' : '🌙';
    if (text) text.textContent = theme === 'dark' ? 'Light' : 'Dark';
  }

  function toggleTheme() {
    applyTheme(getTheme() === 'dark' ? 'light' : 'dark');
  }

  function attachThemedTileLayer(mapInstance) {
    return L.tileLayer(OSM_TILE_URL, {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(mapInstance);
  }

  function showToast(message, type = 'info') {
    const existing = document.querySelector('.toast-banner');
    if (existing) existing.remove();
    const el = document.createElement('div');
    el.className = `toast-banner ${type}`;
    el.setAttribute('role', 'alert');
    el.innerHTML = `<span>${escapeHtml(message)}</span>`;
    const closeBtn = document.createElement('button');
    closeBtn.className = 'btn btn-ghost btn-sm';
    closeBtn.textContent = '✕';
    closeBtn.addEventListener('click', () => el.remove());
    el.appendChild(closeBtn);
    document.body.appendChild(el);
    setTimeout(() => {
      if (el.parentNode) el.remove();
    }, 5000);
  }

  // Initialize theme immediately
  const saved = localStorage.getItem('theme')
    || (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  document.documentElement.setAttribute('data-theme', saved);
  document.addEventListener('DOMContentLoaded', () => applyTheme(saved));

  window.AOT = {
    escapeHtml,
    getLineStyle,
    renderBullet,
    getTheme,
    toggleTheme,
    attachThemedTileLayer,
    showToast,
  };
  window.toggleTheme = toggleTheme;
})();
