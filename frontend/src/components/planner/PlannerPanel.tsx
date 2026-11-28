import { useEffect, useRef, useState } from 'react';
import {
  Accessibility,
  ArrowUpDown,
  Bookmark,
  Check,
  ChevronDown,
  ChevronUp,
  Clock,
  Footprints,
  Loader2,
  Pencil,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  X,
} from 'lucide-react';
import { api } from '../../api/client';
import { useCommutes } from '../../hooks/useCommutes';
import { t } from '../../lib/i18n';
import { formatDistance } from '../../lib/mta';
import { type EndpointValue, useAppStore } from '../../store/useAppStore';
import type { BufferProfile } from '../../types/api';
import { CommuteHub } from './CommuteHub';
import { HeroRouteAnswer } from './HeroRouteAnswer';
import { LocationCombobox } from './LocationCombobox';
import { RouteDetailView } from './RouteDetailView';

const RISK_TIERS: readonly { id: BufferProfile; key: 'tightBuffer' | 'smartBuffer' | 'guaranteedBuffer' }[] = [
  { id: 'tight', key: 'tightBuffer' },
  { id: 'standard', key: 'smartBuffer' },
  { id: 'zero_risk', key: 'guaranteedBuffer' },
];

export function PlannerPanel() {
  const {
    locale,
    origin,
    destination,
    mode,
    arriveBy,
    bufferProfile,
    accessibleOnly,
    formExpanded,
    planResponse,
    selectedRouteIndex,
    selectedRoute,
    inspectingRouteDetail,
    planTrigger,
    setOrigin,
    setDestination,
    swapEndpoints,
    setMode,
    setArriveBy,
    setBufferProfile,
    setAccessibleOnly,
    setFormExpanded,
    setPlanResponse,
    selectRoute,
    setInspectingRouteDetail,
    startTracking,
  } = useAppStore();

  const { saveCommute } = useCommutes();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [optionsOpen, setOptionsOpen] = useState(false);
  const [savingCommute, setSavingCommute] = useState(false);
  const [commuteName, setCommuteName] = useState('');
  const [commuteJustSaved, setCommuteJustSaved] = useState(false);
  const planAbortRef = useRef<AbortController | null>(null);

  useEffect(() => () => planAbortRef.current?.abort(), []);

  const runPlan = async (
    override?: {
      origin?: EndpointValue;
      destination?: EndpointValue;
      mode?: 'leave_now' | 'arrive_by';
      arriveBy?: string;
      bufferProfile?: BufferProfile;
      accessibleOnly?: boolean;
    },
    opts?: { silent?: boolean; preserveView?: boolean }
  ) => {
    const o = override?.origin ?? origin;
    const d = override?.destination ?? destination;
    const m = override?.mode ?? mode;
    const ab = override?.arriveBy ?? arriveBy;
    const bp = override?.bufferProfile ?? bufferProfile;
    const ada = override?.accessibleOnly ?? accessibleOnly;

    if (!o.label.trim() || !d.label.trim()) return;

    planAbortRef.current?.abort();
    const ctrl = new AbortController();
    planAbortRef.current = ctrl;

    if (!opts?.silent) {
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
          accessible_only: ada,
          mode: m,
          arrive_by: m === 'arrive_by' ? ab : undefined,
          buffer_profile: bp,
        },
        ctrl.signal
      );
      if (!ctrl.signal.aborted) {
        setPlanResponse(res, { preserveView: opts?.preserveView });
        setCommuteJustSaved(false);
        setOptionsOpen(false);
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!opts?.silent) {
        setError(err instanceof Error ? err.message : 'Unable to plan route.');
      }
    } finally {
      if (!opts?.silent && planAbortRef.current === ctrl) setLoading(false);
    }
  };

  useEffect(() => {
    if (!planTrigger) return;
    void runPlan(planTrigger);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [planTrigger?.nonce]);

  useEffect(() => {
    if (!planResponse) return;
    const id = window.setInterval(() => {
      void runPlan(undefined, { silent: true, preserveView: true });
    }, 30_000);
    return () => window.clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    planResponse?.origin.display_name,
    planResponse?.destination.display_name,
    mode,
    arriveBy,
    bufferProfile,
    accessibleOnly,
  ]);

  const handleSaveCommute = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!planResponse || !commuteName.trim()) return;
    await saveCommute.mutateAsync({
      name: commuteName.trim(),
      origin_label: planResponse.origin.display_name || origin.label,
      origin_lat: planResponse.origin.latitude,
      origin_lon: planResponse.origin.longitude,
      dest_label: planResponse.destination.display_name || destination.label,
      dest_lat: planResponse.destination.latitude,
      dest_lon: planResponse.destination.longitude,
      mode,
      arrive_by: arriveBy,
      buffer_profile: bufferProfile,
      accessible_only: accessibleOnly,
    });
    setSavingCommute(false);
    setCommuteName('');
    setCommuteJustSaved(true);
  };

  if (inspectingRouteDetail && selectedRoute) {
    return (
      <RouteDetailView
        route={selectedRoute}
        onBack={() => setInspectingRouteDetail(false)}
        onStartTracking={() => startTracking()}
      />
    );
  }

  const hasCustomOptions = bufferProfile !== 'zero_risk' || accessibleOnly;

  return (
    <div className="flex flex-col gap-3.5">
      {/* Ultra-Clean Compact Trip Summary Bar (after planning) */}
      {planResponse && !formExpanded ? (
        <div
          className="rounded-xl px-3.5 py-2.5 space-y-2"
          style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
        >
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0">
              <div className="text-[12.5px] font-semibold truncate" style={{ color: 'var(--ink)' }}>
                {(origin.label || planResponse.origin.display_name).split(',')[0]} →{' '}
                {(destination.label || planResponse.destination.display_name).split(',')[0]}
              </div>
              <div className="text-[11px] text-[var(--ink-muted)] mt-0.5 flex items-center gap-1.5">
                <span>
                  {mode === 'arrive_by'
                    ? `${t(locale, 'arriveBy')} ${planResponse.routes[0]?.leave_by.target_arrival_time ?? arriveBy}`
                    : t(locale, 'leaveNow')}
                </span>
                {bufferProfile !== 'zero_risk' && mode === 'arrive_by' && (
                  <span>
                    · {t(locale, bufferProfile === 'tight' ? 'tightBuffer' : 'smartBuffer')}
                  </span>
                )}
                {accessibleOnly && <span>· ADA</span>}
              </div>
            </div>

            <div className="flex items-center gap-1 shrink-0">
              <button
                type="button"
                onClick={() => {
                  setSavingCommute((v) => !v);
                  if (!commuteName) {
                    const shortDest = (destination.label || planResponse.destination.display_name).split(',')[0];
                    setCommuteName(shortDest.slice(0, 24));
                  }
                }}
                title={t(locale, 'saveCommute')}
                aria-label={t(locale, 'saveCommute')}
                className="p-1.5 rounded-lg hover:bg-[var(--surface-hover)] cursor-pointer transition-colors"
                style={{ color: commuteJustSaved ? 'var(--emerald)' : 'var(--ink-secondary)' }}
              >
                {commuteJustSaved ? <Check className="w-3.5 h-3.5" /> : <Bookmark className="w-3.5 h-3.5" />}
              </button>
              <button
                type="button"
                onClick={() => setFormExpanded(true)}
                className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11.5px] font-semibold hover:bg-[var(--surface-hover)] cursor-pointer transition-colors"
                style={{ background: 'var(--surface-solid)', border: '1px solid var(--line)', color: 'var(--ink)' }}
              >
                <Pencil className="w-3 h-3" />
                <span>{t(locale, 'editTrip')}</span>
              </button>
            </div>
          </div>

          {savingCommute && (
            <form onSubmit={handleSaveCommute} className="flex items-center gap-1.5 pt-1">
              <input
                type="text"
                value={commuteName}
                onChange={(e) => setCommuteName(e.target.value)}
                placeholder={t(locale, 'commuteNamePlaceholder')}
                autoFocus
                maxLength={60}
                className="flex-1 min-w-0 h-8 px-2.5 rounded-lg text-[12px] font-medium outline-none"
                style={{ background: 'var(--surface-solid)', border: '1px solid var(--line-strong)', color: 'var(--ink)' }}
              />
              <button
                type="submit"
                disabled={saveCommute.isPending || !commuteName.trim()}
                className="h-8 px-2.5 rounded-lg text-[11.5px] font-semibold cursor-pointer disabled:opacity-50"
                style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
              >
                {t(locale, 'add')}
              </button>
              <button
                type="button"
                onClick={() => setSavingCommute(false)}
                className="p-1.5 rounded-lg hover:bg-[var(--surface-hover)] text-[var(--ink-muted)] cursor-pointer"
                aria-label={t(locale, 'cancel')}
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </form>
          )}
        </div>
      ) : (
        /* Clean, Quiet Trip Composer (Zero Jargon — Buffer & ADA tucked in Options) */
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

          {/* Single Clean Timing Row: Arrive by [Time] | Leave now */}
          <div className="flex items-center justify-between gap-2">
            <div
              className="inline-flex p-0.5 rounded-lg text-[12px] font-semibold"
              style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
            >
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
            </div>

            {mode === 'arrive_by' && (
              <input
                type="time"
                value={arriveBy}
                onChange={(e) => setArriveBy(e.target.value)}
                aria-label="Target arrival time"
                className="h-8 px-2 rounded-lg font-mono-num text-[12.5px] font-bold outline-none"
                style={{
                  background: 'var(--surface-muted)',
                  border: '1px solid var(--line)',
                  color: 'var(--ink)',
                }}
              />
            )}
          </div>

          {/* Primary Action */}
          <div className="flex items-center gap-2">
            <button
              type="submit"
              disabled={loading || !origin.label.trim() || !destination.label.trim()}
              className="flex-1 h-10 rounded-xl text-[13px] font-semibold inline-flex items-center justify-center gap-2 transition-opacity disabled:opacity-45 cursor-pointer"
              style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
            >
              {loading ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>{t(locale, 'planning')}</span>
                </>
              ) : (
                <>
                  {mode === 'arrive_by' ? <ShieldCheck className="w-4 h-4" /> : <Search className="w-3.5 h-3.5" />}
                  <span>{mode === 'arrive_by' ? t(locale, 'findRoutes') : t(locale, 'findRouteNow')}</span>
                </>
              )}
            </button>

            {planResponse && (
              <button
                type="button"
                onClick={() => setFormExpanded(false)}
                className="h-10 px-3 rounded-xl text-[12px] font-semibold cursor-pointer hover:bg-[var(--surface-hover)]"
                style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
              >
                {t(locale, 'cancel')}
              </button>
            )}
          </div>

          {/* Quiet Progressive Disclosure: Buffer & ADA tucked neatly out of the way */}
          <div>
            <button
              type="button"
              onClick={() => setOptionsOpen((v) => !v)}
              aria-expanded={optionsOpen}
              className="inline-flex items-center gap-1.5 text-[11.5px] font-medium hover:text-[var(--ink)] cursor-pointer transition-colors"
              style={{ color: hasCustomOptions ? 'var(--ink)' : 'var(--ink-muted)' }}
            >
              <SlidersHorizontal className="w-3 h-3" />
              <span>
                {t(locale, 'options')}
                {hasCustomOptions &&
                  ` (${[
                    bufferProfile !== 'zero_risk'
                      ? t(locale, bufferProfile === 'tight' ? 'tightBuffer' : 'smartBuffer')
                      : null,
                    accessibleOnly ? 'ADA' : null,
                  ]
                    .filter(Boolean)
                    .join(', ')})`}
              </span>
              {optionsOpen ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
            </button>

            {optionsOpen && (
              <div
                className="mt-2 p-3 rounded-xl space-y-2.5"
                style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
              >
                {mode === 'arrive_by' && (
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11.5px] font-medium" style={{ color: 'var(--ink-secondary)' }}>
                      {t(locale, 'bufferHeading')}
                    </span>
                    <div
                      className="inline-flex p-0.5 rounded-lg text-[11px] font-semibold"
                      style={{ background: 'var(--surface-solid)', border: '1px solid var(--line)' }}
                    >
                      {RISK_TIERS.map((tier) => (
                        <button
                          key={tier.id}
                          type="button"
                          onClick={() => setBufferProfile(tier.id)}
                          className="px-2 py-0.5 rounded-md cursor-pointer transition-colors"
                          style={{
                            background: bufferProfile === tier.id ? 'var(--accent)' : 'transparent',
                            color: bufferProfile === tier.id ? 'var(--accent-fg)' : 'var(--ink-muted)',
                          }}
                        >
                          {t(locale, tier.key)}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                <label className="flex items-center justify-between gap-2 cursor-pointer text-[11.5px] font-medium">
                  <span className="inline-flex items-center gap-1.5" style={{ color: 'var(--ink-secondary)' }}>
                    <Accessibility className="w-3.5 h-3.5" />
                    <span>{t(locale, 'adaOnly')}</span>
                  </span>
                  <input
                    type="checkbox"
                    checked={accessibleOnly}
                    onChange={(e) => setAccessibleOnly(e.target.checked)}
                    className="w-4 h-4 accent-[var(--emerald)] cursor-pointer"
                  />
                </label>
              </div>
            )}
          </div>
        </form>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-lg p-3 text-[12px] font-medium"
          style={{ background: 'var(--crimson-soft)', color: 'var(--crimson)' }}
        >
          {error}
        </div>
      )}

      {/* Results: Single Hero Answer OR Home Commute Hub */}
      {planResponse ? (
        <div className="space-y-3">
          {planResponse.direct_walk_hint && (
            <div
              className="rounded-xl px-3.5 py-2.5 text-[12px] flex items-center gap-2"
              style={{ background: 'var(--emerald-soft)', color: 'var(--emerald)' }}
            >
              <Footprints className="w-4 h-4 shrink-0" />
              <span>
                Close enough to walk: ~<strong>{planResponse.direct_walk_hint.duration_min} min</strong> (
                {formatDistance(planResponse.direct_walk_hint.distance_m)}).
              </span>
            </div>
          )}

          <HeroRouteAnswer
            routes={planResponse.routes}
            selectedIndex={selectedRouteIndex}
            locale={locale}
            onSelect={(idx) => selectRoute(idx, false)}
            onInspect={() => selectRoute(selectedRouteIndex, true)}
            onTrack={() => startTracking(selectedRouteIndex)}
          />
        </div>
      ) : (
        <CommuteHub />
      )}
    </div>
  );
}
