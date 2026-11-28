import { useQuery } from '@tanstack/react-query';
import { Layers, Moon, Radio, Sun, TrainFront } from 'lucide-react';
import { api } from '../../api/client';
import { t } from '../../lib/i18n';
import { useAppStore } from '../../store/useAppStore';

export function MapHud() {
  const {
    theme,
    locale,
    showTracks,
    showTrains,
    showStations,
    toggleTheme,
    setLocale,
    setShowTracks,
    setShowTrains,
    setShowStations,
    setActiveTab,
  } = useAppStore();

  const { data: status } = useQuery({
    queryKey: ['network-status'],
    queryFn: api.getNetworkStatus,
    refetchInterval: 45000,
  });

  const pulseColor =
    status?.counts.suspended
      ? 'var(--crimson)'
      : status?.counts.delays
        ? 'var(--amber)'
        : 'var(--emerald)';

  return (
    <div className="fixed top-3.5 right-3.5 z-20 flex items-center gap-2 flex-wrap justify-end pointer-events-none">
      {/* Live Network Pulse Pill */}
      {status && (
        <button
          type="button"
          onClick={() => setActiveTab('live')}
          className="pointer-events-auto glass-panel h-9 px-3 rounded-full inline-flex items-center gap-2 text-[12px] font-semibold cursor-pointer transition-opacity hover:opacity-90"
        >
          <span className="w-2 h-2 rounded-full" style={{ background: pulseColor }} />
          <span className="font-mono-num">{status.live_train_count}</span>
          <span className="hidden sm:inline text-[var(--ink-secondary)]">{t(locale, 'liveTrains')}</span>
        </button>
      )}

      {/* Map Layer Toggles */}
      <div className="pointer-events-auto glass-panel h-9 px-1 rounded-full hidden md:inline-flex items-center gap-0.5 text-[11.5px] font-semibold">
        <button
          type="button"
          onClick={() => setShowTracks(!showTracks)}
          className="px-2.5 h-7 rounded-full inline-flex items-center gap-1 cursor-pointer transition-colors"
          style={{
            background: showTracks ? 'var(--surface-hover)' : 'transparent',
            color: showTracks ? 'var(--ink)' : 'var(--ink-muted)',
          }}
        >
          <Layers className="w-3 h-3" />
          <span>{t(locale, 'tracks')}</span>
        </button>
        <button
          type="button"
          onClick={() => setShowTrains(!showTrains)}
          className="px-2.5 h-7 rounded-full inline-flex items-center gap-1 cursor-pointer transition-colors"
          style={{
            background: showTrains ? 'var(--surface-hover)' : 'transparent',
            color: showTrains ? 'var(--ink)' : 'var(--ink-muted)',
          }}
        >
          <Radio className="w-3 h-3" />
          <span>{t(locale, 'trains')}</span>
        </button>
        <button
          type="button"
          onClick={() => setShowStations(!showStations)}
          className="px-2.5 h-7 rounded-full inline-flex items-center gap-1 cursor-pointer transition-colors"
          style={{
            background: showStations ? 'var(--surface-hover)' : 'transparent',
            color: showStations ? 'var(--ink)' : 'var(--ink-muted)',
          }}
        >
          <TrainFront className="w-3 h-3" />
          <span>{t(locale, 'stations')}</span>
        </button>
      </div>

      {/* Language & Theme Controls */}
      <div className="pointer-events-auto glass-panel h-9 px-1 rounded-full inline-flex items-center gap-0.5 text-[11px] font-bold">
        <button
          type="button"
          onClick={() => setLocale(locale === 'en' ? 'es' : 'en')}
          className="px-2.5 h-7 rounded-full cursor-pointer transition-colors hover:bg-[var(--surface-hover)]"
          title="Switch language (EN / ES)"
        >
          {locale.toUpperCase()}
        </button>
        <button
          type="button"
          onClick={toggleTheme}
          className="w-7 h-7 rounded-full inline-flex items-center justify-center cursor-pointer transition-colors hover:bg-[var(--surface-hover)]"
          aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
          title={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
        >
          {theme === 'dark' ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
        </button>
      </div>
    </div>
  );
}
