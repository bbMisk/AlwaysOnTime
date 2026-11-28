import { useEffect, useState } from 'react';
import { ChevronDown, ChevronUp, Home, Loader2, MapPin, Navigation, X } from 'lucide-react';
import { t } from '../../lib/i18n';
import { useAppStore, useMapInteraction } from '../../store/useAppStore';
import { SystemStatusDrawer } from '../live/SystemStatusDrawer';
import { SubwayMap } from '../map/SubwayMap';
import { PlannerPanel } from '../planner/PlannerPanel';
import { StationDrawer } from '../station/StationDrawer';
import { DepartureTracker } from '../tracking/DepartureTracker';
import { MapHud } from './MapHud';

type SheetSnap = 'peek' | 'half' | 'full';

const SNAP_HEIGHT: Record<SheetSnap, string> = {
  peek: 'h-[104px]',
  half: 'h-[50vh]',
  full: 'h-[82vh]',
};

export function AppShell() {
  const {
    locale,
    selectedStationId,
    statusDrawerOpen,
    trackingActive,
    planResponse,
    selectedRoute,
    origin,
    destination,
    selectRoute,
    stopTracking,
    resetToHome,
    setOrigin,
    setDestination,
    setFormExpanded,
    requestPlan,
  } = useAppStore();

  const { mapPin, setMapPin } = useMapInteraction();
  const [mobileSnap, setMobileSnap] = useState<SheetSnap>('half');

  // Auto-adjust mobile snap cleanly when entering results or tracking
  useEffect(() => {
    if (planResponse || selectedStationId !== null || statusDrawerOpen || trackingActive) {
      setMobileSnap('half');
    }
  }, [planResponse, selectedStationId, statusDrawerOpen, trackingActive]);

  const hasSubView =
    Boolean(planResponse) || selectedStationId !== null || statusDrawerOpen || trackingActive;

  const cycleMobileSnap = () => {
    setMobileSnap((prev) => (prev === 'peek' ? 'half' : prev === 'half' ? 'full' : 'peek'));
  };

  const applyMapPin = (role: 'origin' | 'destination') => {
    if (!mapPin) return;
    const ep = { label: mapPin.label, lat: mapPin.lat, lon: mapPin.lon };
    setMapPin(null);
    if (role === 'origin') {
      setOrigin(ep);
      if (destination.label.trim()) {
        requestPlan({ origin: ep });
      } else {
        setFormExpanded(true);
      }
    } else {
      setDestination(ep);
      if (origin.label.trim()) {
        requestPlan({ destination: ep });
      } else {
        setFormExpanded(true);
      }
    }
  };

  return (
    <div className="relative w-full h-full overflow-hidden">
      {/* 100vw × 100vh Interactive WebGL NYC Subway Decision Map */}
      <SubwayMap />

      {/* Minimal 2-Pill Top-Right HUD */}
      <MapHud />

      {/* Instant Floating Map-Pin Action Bar (centered cleanly over visible map canvas) */}
      {mapPin && (
        <div
          className="glass-panel fixed z-30 bottom-5 left-1/2 -translate-x-1/2 md:left-[calc(50%+216px)] md:bottom-6 rounded-2xl p-3 w-[min(92vw,320px)] space-y-2.5"
          role="dialog"
          aria-label="Selected map location"
        >
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-start gap-2 min-w-0">
              <MapPin className="w-4 h-4 shrink-0 mt-0.5 text-[var(--ink)]" />
              <div className="min-w-0">
                <div className="text-[12.5px] font-semibold leading-snug truncate">{mapPin.label}</div>
                {mapPin.loading && (
                  <div className="inline-flex items-center gap-1 text-[10.5px] text-[var(--ink-muted)] mt-0.5">
                    <Loader2 className="w-3 h-3 animate-spin" />
                    <span>Locating address…</span>
                  </div>
                )}
              </div>
            </div>
            <button
              type="button"
              onClick={() => setMapPin(null)}
              className="p-1 rounded-lg hover:bg-[var(--surface-hover)] text-[var(--ink-muted)] cursor-pointer"
              aria-label="Dismiss pin"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
          <div className="grid grid-cols-2 gap-1.5">
            <button
              type="button"
              onClick={() => applyMapPin('origin')}
              className="py-1.5 px-2.5 rounded-lg text-[12px] font-semibold inline-flex items-center justify-center gap-1.5 cursor-pointer hover:bg-[var(--surface-hover)]"
              style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
            >
              <Navigation className="w-3.5 h-3.5 text-[var(--emerald)]" />
              <span>{t(locale, 'fromHere')}</span>
            </button>
            <button
              type="button"
              onClick={() => applyMapPin('destination')}
              className="py-1.5 px-2.5 rounded-lg text-[12px] font-semibold inline-flex items-center justify-center gap-1.5 cursor-pointer hover:bg-[var(--surface-hover)]"
              style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
            >
              <Navigation className="w-3.5 h-3.5 text-[var(--crimson)]" />
              <span>{t(locale, 'toHere')}</span>
            </button>
          </div>
        </div>
      )}

      {/* Tab-Free Progressive Floating Rail (Desktop Left / 3-Snap Sheet on Mobile) */}
      <aside
        aria-label="AlwaysOnTime Transit Console"
        className={`glass-panel fixed z-30 flex flex-col overflow-hidden transition-[height] duration-200
          left-0 right-0 bottom-0 rounded-t-2xl ${SNAP_HEIGHT[mobileSnap]}
          md:top-3.5 md:left-3.5 md:bottom-3.5 md:right-auto md:w-[416px] md:h-auto md:rounded-2xl`}
      >
        {/* Mobile 3-Snap Tactile Grab Handle */}
        <button
          type="button"
          onClick={cycleMobileSnap}
          className="md:hidden w-full pt-2 pb-1 flex items-center justify-center cursor-pointer shrink-0"
          aria-label="Resize panel"
        >
          <span className="w-9 h-1 rounded-full" style={{ background: 'var(--line-strong)' }} />
        </button>

        {/* Minimal Editorial Brand Header (No Tab Bar Clutter!) */}
        <header
          className="px-4 py-2.5 md:py-3 shrink-0 flex items-center justify-between gap-2"
          style={{ borderBottom: '1px solid var(--line)' }}
        >
          <button
            type="button"
            onClick={resetToHome}
            className="flex items-center gap-2.5 cursor-pointer hover:opacity-85 transition-opacity"
          >
            <div
              className="w-6 h-6 rounded-md flex items-center justify-center text-[12px] font-bold tracking-tight"
              style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
            >
              A
            </div>
            <div className="flex items-baseline gap-1.5">
              <span className="text-[14.5px] font-bold tracking-tight">AlwaysOnTime</span>
              <span className="text-[10.5px] font-medium text-[var(--ink-muted)]">NYC</span>
            </div>
          </button>

          <div className="flex items-center gap-1">
            {hasSubView && (
              <button
                type="button"
                onClick={resetToHome}
                className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11.5px] font-semibold text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)] cursor-pointer transition-colors"
                title={t(locale, 'newTrip')}
              >
                <Home className="w-3.5 h-3.5" />
                <span>{t(locale, 'newTrip')}</span>
              </button>
            )}

            <button
              type="button"
              onClick={cycleMobileSnap}
              className="md:hidden p-1.5 rounded-lg hover:bg-[var(--surface-hover)] text-[var(--ink-secondary)] cursor-pointer"
              aria-label={mobileSnap === 'full' ? 'Collapse sheet' : 'Expand sheet'}
            >
              {mobileSnap === 'full' ? <ChevronDown className="w-4 h-4" /> : <ChevronUp className="w-4 h-4" />}
            </button>
          </div>
        </header>

        {/* Progressive Rail Content (kept mounted during mobile peek so timers/state persist) */}
        <div
          className={`flex-1 overflow-y-auto rail-scroll p-4 ${mobileSnap === 'peek' ? 'hidden md:block' : 'block'}`}
        >
          {selectedStationId !== null ? (
            <StationDrawer stationId={selectedStationId} />
          ) : statusDrawerOpen ? (
            <SystemStatusDrawer />
          ) : trackingActive && selectedRoute && planResponse ? (
            <DepartureTracker
              route={selectedRoute}
              alternatives={planResponse.routes}
              onSwitchRoute={(idx) => selectRoute(idx, false)}
              onStop={stopTracking}
            />
          ) : (
            <PlannerPanel />
          )}
        </div>

        {mobileSnap === 'peek' && (
          <div className="px-4 py-2 text-[12px] text-[var(--ink-secondary)] flex items-center justify-between md:hidden">
            <span className="truncate font-medium">
              {selectedRoute
                ? `${t(locale, 'leave')} ${selectedRoute.leave_by.leave_by_time} · ${selectedRoute.time_breakdown.total_min}m`
                : t(locale, 'destPlaceholder')}
            </span>
            <button
              type="button"
              onClick={() => setMobileSnap('half')}
              className="font-semibold text-[var(--ink)] shrink-0 ml-2 cursor-pointer"
            >
              Open
            </button>
          </div>
        )}
      </aside>
    </div>
  );
}
