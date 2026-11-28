import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Check, Layers, Moon, Sun } from 'lucide-react';
import { api } from '../../api/client';
import { t } from '../../lib/i18n';
import { useAppStore } from '../../store/useAppStore';

/** Calm 2-pill floating HUD: System Status Pulse + Compact Controls (Layers popover, EN/ES, Theme). */
export function MapHud() {
  const {
    theme,
    locale,
    statusDrawerOpen,
    showTracks,
    showAllTrains,
    showStations,
    toggleTheme,
    setLocale,
    setStatusDrawerOpen,
    setShowTracks,
    setShowAllTrains,
    setShowStations,
  } = useAppStore();

  const [layersOpen, setLayersOpen] = useState(false);
  const popRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!layersOpen) return;
    const onDown = (e: MouseEvent) => {
      if (popRef.current && !popRef.current.contains(e.target as Node)) {
        setLayersOpen(false);
      }
    };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [layersOpen]);

  const { data: status } = useQuery({
    queryKey: ['network-status'],
    queryFn: api.getNetworkStatus,
    refetchInterval: 45_000,
  });

  const pulseColor = status?.counts.suspended
    ? 'var(--crimson)'
    : status?.counts.delays
      ? 'var(--amber)'
      : 'var(--emerald)';

  const statusHeadline = !status
    ? t(locale, 'systemStatus')
    : status.counts.suspended > 0
      ? `${status.counts.suspended} ${t(locale, 'susp')}`
      : status.counts.delays > 0
        ? `${status.counts.delays} ${t(locale, 'delays')}`
        : status.active_alert_count > 0
          ? `${status.active_alert_count} ${t(locale, 'alerts')}`
          : t(locale, 'allClear');

  return (
    <div className="fixed top-3.5 right-3.5 z-20 flex items-center gap-2 pointer-events-none">
      {/* Pill 1: System Status Pulse -> opens Contextual System Status Drawer */}
      <button
        type="button"
        onClick={() => setStatusDrawerOpen(!statusDrawerOpen)}
        aria-expanded={statusDrawerOpen}
        className="pointer-events-auto glass-panel h-9 px-3 rounded-full inline-flex items-center gap-2 text-[12px] font-semibold cursor-pointer transition-all hover:opacity-90"
        style={{
          outline: statusDrawerOpen ? '1.5px solid var(--ink)' : 'none',
        }}
      >
        <span className="w-2 h-2 rounded-full shrink-0" style={{ background: pulseColor }} />
        <span>{statusHeadline}</span>
        {status && (
          <span className="hidden sm:inline font-mono-num text-[11px] text-[var(--ink-muted)]">
            · {status.live_train_count} {t(locale, 'liveTrains')}
          </span>
        )}
      </button>

      {/* Pill 2: Compact Controls (Layers Popover + EN/ES + Light/Dark) */}
      <div
        ref={popRef}
        className="relative pointer-events-auto glass-panel h-9 px-1 rounded-full inline-flex items-center gap-0.5 text-[11px] font-bold"
      >
        <button
          type="button"
          onClick={() => setLayersOpen((v) => !v)}
          aria-expanded={layersOpen}
          aria-label={t(locale, 'mapLayers')}
          title={t(locale, 'mapLayers')}
          className="w-7 h-7 rounded-full inline-flex items-center justify-center cursor-pointer transition-colors hover:bg-[var(--surface-hover)]"
          style={{ background: layersOpen ? 'var(--surface-hover)' : 'transparent' }}
        >
          <Layers className="w-3.5 h-3.5" />
        </button>

        <button
          type="button"
          onClick={() => setLocale(locale === 'en' ? 'es' : 'en')}
          className="px-2 h-7 rounded-full cursor-pointer transition-colors hover:bg-[var(--surface-hover)]"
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

        {/* Clean Layers Popover */}
        {layersOpen && (
          <div
            className="absolute right-0 top-[calc(100%+8px)] w-48 rounded-xl p-1.5 space-y-0.5"
            style={{
              background: 'var(--surface-solid)',
              border: '1px solid var(--line-strong)',
              boxShadow: 'var(--panel-shadow)',
            }}
          >
            <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-[var(--ink-muted)]">
              {t(locale, 'mapLayers')}
            </div>
            {(
              [
                { label: t(locale, 'tracks'), checked: showTracks, toggle: () => setShowTracks(!showTracks) },
                { label: t(locale, 'stations'), checked: showStations, toggle: () => setShowStations(!showStations) },
                {
                  label: t(locale, 'allNycTrains'),
                  checked: showAllTrains,
                  toggle: () => setShowAllTrains(!showAllTrains),
                },
              ] as const
            ).map((item) => (
              <button
                key={item.label}
                type="button"
                role="menuitemcheckbox"
                aria-checked={item.checked}
                onClick={item.toggle}
                className="w-full px-2 py-1.5 rounded-lg text-[12px] font-medium flex items-center justify-between gap-2 hover:bg-[var(--surface-hover)] cursor-pointer text-left"
                style={{ color: 'var(--ink)' }}
              >
                <span>{item.label}</span>
                <span
                  className="w-4 h-4 rounded flex items-center justify-center"
                  style={{
                    background: item.checked ? 'var(--accent)' : 'var(--surface-muted)',
                    color: item.checked ? 'var(--accent-fg)' : 'transparent',
                    border: '1px solid var(--line-strong)',
                  }}
                >
                  <Check className="w-3 h-3" />
                </span>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
