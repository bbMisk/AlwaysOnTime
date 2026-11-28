import { useEffect, useRef, useState } from 'react';
import { Accessibility, ArrowUpDown, Clock, Footprints, Loader2, RefreshCw, Search } from 'lucide-react';
import { api } from '../../api/client';
import { t } from '../../lib/i18n';
import { formatDistance, PRESET_TRIPS } from '../../lib/mta';
import { useAppStore } from '../../store/useAppStore';
import { LocationCombobox } from './LocationCombobox';
import { RouteCard } from './RouteCard';
import { RouteDetailView } from './RouteDetailView';

export function PlannerPanel() {
  const {
    locale,
    origin,
    destination,
    mode,
    arriveBy,
    bufferProfile,
    accessibleOnly,
    planResponse,
    selectedRouteIndex,
    selectedRoute,
    inspectingRouteDetail,
    setOrigin,
    setDestination,
    swapEndpoints,
    setMode,
    setArriveBy,
    setBufferProfile,
    setAccessibleOnly,
    setPlanResponse,
    selectRoute,
    setInspectingRouteDetail,
  } = useAppStore();

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const planAbortRef = useRef<AbortController | null>(null);

  useEffect(() => () => planAbortRef.current?.abort(), []);

  const runPlan = async (
    override?: {
      origin: { label: string; lat?: number; lon?: number };
      destination: { label: string; lat?: number; lon?: number };
    },
    silent = false
  ) => {
    const o = override?.origin ?? origin;
    const d = override?.destination ?? destination;
    if (!o.label.trim() || !d.label.trim()) return;

    planAbortRef.current?.abort();
    const ctrl = new AbortController();
    planAbortRef.current = ctrl;

    if (!silent) {
      setLoading(true);
      setError(null);
    }

    try {
      const res = await api.planRoute(
        {
          origin: o.label.trim(),
          origin_lat: o.lat,
          origin_lon: o.lon,
          destination: d.label.trim(),
          dest_lat: d.lat,
          dest_lon: d.lon,
          accessible_only: accessibleOnly,
          mode,
          arrive_by: mode === 'arrive_by' ? arriveBy : undefined,
          buffer_profile: bufferProfile,
        },
        ctrl.signal
      );
      if (!ctrl.signal.aborted) {
        setPlanResponse(res);
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!silent) {
        setError(err instanceof Error ? err.message : 'Unable to plan route.');
      }
    } finally {
      if (!silent && planAbortRef.current === ctrl) setLoading(false);
    }
  };

  // Auto-refresh active plan every 30s so live countdowns never go stale
  useEffect(() => {
    if (!planResponse) return;
    const id = window.setInterval(() => {
      void runPlan(undefined, true);
    }, 30000);
    return () => window.clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [planResponse?.origin.display_name, planResponse?.destination.display_name, mode, arriveBy, bufferProfile, accessibleOnly]);

  if (inspectingRouteDetail && selectedRoute) {
    return (
      <RouteDetailView
        route={selectedRoute}
        onBack={() => setInspectingRouteDetail(false)}
      />
    );
  }

  return (
    <div className="flex flex-col gap-3.5">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void runPlan();
        }}
        className="space-y-2.5"
      >
        <div className="flex items-center gap-2">
          <div className="flex-1 space-y-2 min-w-0">
            <LocationCombobox
              id="origin-input"
              value={origin}
              onChange={setOrigin}
              placeholder={t(locale, 'originPlaceholder')}
              markerVariant="origin"
            />
            <LocationCombobox
              id="dest-input"
              value={destination}
              onChange={setDestination}
              placeholder={t(locale, 'destPlaceholder')}
              markerVariant="destination"
            />
          </div>

          <button
            type="button"
            onClick={swapEndpoints}
            className="w-8 h-8 rounded-lg flex items-center justify-center shrink-0 cursor-pointer transition-colors hover:bg-[var(--surface-hover)]"
            style={{ border: '1px solid var(--line)', color: 'var(--ink-secondary)' }}
            title="Swap origin and destination"
            aria-label="Swap origin and destination"
          >
            <ArrowUpDown className="w-3.5 h-3.5" />
          </button>
        </div>

        {/* Mode & ADA Controls */}
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div
            className="inline-flex p-0.5 rounded-lg text-[11.5px] font-semibold"
            style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
          >
            <button
              type="button"
              onClick={() => setMode('leave_now')}
              className="px-2.5 py-1 rounded-md transition-colors cursor-pointer"
              style={{
                background: mode === 'leave_now' ? 'var(--surface-solid)' : 'transparent',
                color: mode === 'leave_now' ? 'var(--ink)' : 'var(--ink-muted)',
              }}
            >
              {t(locale, 'leaveNow')}
            </button>
            <button
              type="button"
              onClick={() => setMode('arrive_by')}
              className="px-2.5 py-1 rounded-md transition-colors cursor-pointer inline-flex items-center gap-1"
              style={{
                background: mode === 'arrive_by' ? 'var(--surface-solid)' : 'transparent',
                color: mode === 'arrive_by' ? 'var(--ink)' : 'var(--ink-muted)',
              }}
            >
              <Clock className="w-3 h-3" />
              <span>{t(locale, 'arriveBy')}</span>
            </button>
          </div>

          <button
            type="button"
            onClick={() => setAccessibleOnly(!accessibleOnly)}
            aria-pressed={accessibleOnly}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11.5px] font-semibold cursor-pointer transition-colors"
            style={{
              background: accessibleOnly ? 'var(--emerald-soft)' : 'var(--surface-muted)',
              color: accessibleOnly ? 'var(--emerald)' : 'var(--ink-secondary)',
              border: accessibleOnly ? '1px solid var(--emerald)' : '1px solid var(--line)',
            }}
          >
            <Accessibility className="w-3.5 h-3.5" />
            <span>ADA</span>
          </button>
        </div>

        {/* Arrive-By time & risk buffer controls */}
        {mode === 'arrive_by' && (
          <div
            className="flex items-center justify-between gap-2 p-2 rounded-lg"
            style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
          >
            <input
              type="time"
              value={arriveBy}
              onChange={(e) => setArriveBy(e.target.value)}
              aria-label="Target arrival time"
              className="font-mono-num text-[12.5px] font-semibold bg-transparent outline-none px-1"
              style={{ color: 'var(--ink)' }}
            />
            <div className="inline-flex gap-1 text-[11px] font-semibold">
              {(['standard', 'zero_risk'] as const).map((prof) => (
                <button
                  key={prof}
                  type="button"
                  onClick={() => setBufferProfile(prof)}
                  className="px-2 py-0.5 rounded cursor-pointer transition-colors"
                  style={{
                    background: bufferProfile === prof ? 'var(--accent)' : 'transparent',
                    color: bufferProfile === prof ? 'var(--accent-fg)' : 'var(--ink-muted)',
                  }}
                >
                  {prof === 'standard' ? t(locale, 'standardBuffer') : t(locale, 'zeroRiskBuffer')}
                </button>
              ))}
            </div>
          </div>
        )}

        <button
          type="submit"
          disabled={loading || !origin.label.trim() || !destination.label.trim()}
          className="w-full h-10 rounded-lg text-[13px] font-semibold inline-flex items-center justify-center gap-2 transition-opacity disabled:opacity-45 cursor-pointer"
          style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
        >
          {loading ? (
            <>
              <Loader2 className="w-4 h-4 animate-spin" />
              <span>{t(locale, 'planning')}</span>
            </>
          ) : (
            <>
              <Search className="w-3.5 h-3.5" />
              <span>{t(locale, 'findRoutes')}</span>
            </>
          )}
        </button>
      </form>

      {error && (
        <div
          role="alert"
          className="rounded-lg p-3 text-[12px] font-medium"
          style={{ background: 'var(--crimson-soft)', color: 'var(--crimson)' }}
        >
          {error}
        </div>
      )}

      {/* Results List */}
      {planResponse ? (
        <div className="space-y-2.5">
          <div className="flex items-center justify-between text-[11px]" style={{ color: 'var(--ink-muted)' }}>
            <span>
              {planResponse.routes.length} {t(locale, 'corridors')} · {t(locale, 'updated')} {planResponse.generated_at}
            </span>
            <button
              type="button"
              onClick={() => void runPlan()}
              className="inline-flex items-center gap-1 font-semibold hover:text-[var(--ink)] cursor-pointer"
            >
              <RefreshCw className={`w-3 h-3 ${loading ? 'animate-spin' : ''}`} />
              <span>{t(locale, 'refresh')}</span>
            </button>
          </div>

          {planResponse.direct_walk_hint && (
            <div
              className="rounded-lg px-3 py-2 text-[11.5px] flex items-center gap-2"
              style={{ background: 'var(--emerald-soft)', color: 'var(--emerald)' }}
            >
              <Footprints className="w-3.5 h-3.5 shrink-0" />
              <span>
                Short trip: walking directly is ~<strong>{planResponse.direct_walk_hint.duration_min} min</strong> (
                {formatDistance(planResponse.direct_walk_hint.distance_m)}).
              </span>
            </div>
          )}

          <div className="space-y-2.5">
            {planResponse.routes.map((route, idx) => (
              <RouteCard
                key={route.id}
                route={route}
                selected={idx === selectedRouteIndex}
                locale={locale}
                onSelect={() => selectRoute(idx, false)}
                onInspect={() => selectRoute(idx, true)}
              />
            ))}
          </div>
        </div>
      ) : (
        <div className="pt-1 space-y-3">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider mb-2" style={{ color: 'var(--ink-muted)' }}>
              {t(locale, 'quickTrips')}
            </div>
            <div className="grid grid-cols-1 gap-1.5">
              {PRESET_TRIPS.map((trip) => (
                <button
                  key={trip.label}
                  type="button"
                  onClick={() => {
                    setOrigin(trip.origin);
                    setDestination(trip.destination);
                    void runPlan({ origin: trip.origin, destination: trip.destination });
                  }}
                  className="w-full text-left px-3 py-2 rounded-lg text-[12.5px] font-medium transition-colors hover:bg-[var(--surface-hover)] cursor-pointer flex items-center justify-between"
                  style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
                >
                  <span>{trip.label}</span>
                  <span className="text-[11px] text-[var(--ink-muted)]">{t(locale, 'run')}</span>
                </button>
              ))}
            </div>
          </div>

          <p className="text-[11.5px] leading-relaxed" style={{ color: 'var(--ink-muted)' }}>
            {t(locale, 'mapHint')}
          </p>
        </div>
      )}
    </div>
  );
}
