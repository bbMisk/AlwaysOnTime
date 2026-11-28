import { useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  Play,
} from 'lucide-react';
import { t, translateStrategyBadge, type Locale } from '../../lib/i18n';
import type { RouteOption } from '../../types/api';
import { SubwayBullet } from '../common/SubwayBullet';

interface HeroRouteAnswerProps {
  routes: RouteOption[];
  selectedIndex: number;
  locale: Locale;
  onSelect: (idx: number) => void;
  onInspect: () => void;
  onTrack: () => void;
}

function shortRelativeLeave(leaveEpoch: number | null, locale: Locale): string | null {
  if (!leaveEpoch) return null;
  const diffMin = Math.round((leaveEpoch * 1000 - Date.now()) / 60_000);
  if (diffMin <= 1) return null;
  if (diffMin < 60) return locale === 'es' ? `en ${diffMin}m` : `in ${diffMin}m`;
  const hrs = Math.floor(diffMin / 60);
  const mins = diffMin % 60;
  if (hrs < 5) {
    return locale === 'es'
      ? mins > 0
        ? `en ${hrs}h ${mins}m`
        : `en ${hrs}h`
      : mins > 0
        ? `in ${hrs}h ${mins}m`
        : `in ${hrs}h`;
  }
  return null;
}

/** Zero-prose, glanceable Hero Answer with direct visual primary vs. missed-train comparison. */
export function HeroRouteAnswer({
  routes,
  selectedIndex,
  locale,
  onSelect,
  onInspect,
  onTrack,
}: HeroRouteAnswerProps) {
  const [showAlternatives, setShowAlternatives] = useState(false);
  const route = routes[selectedIndex] ?? routes[0];
  if (!route) return null;

  const lb = route.leave_by;
  const isArriveBy = lb.mode === 'arrive_by';
  const leaveNowLabel = lb.leave_by_time === 'Now';
  const relLeave = isArriveBy ? shortRelativeLeave(lb.leave_by_epoch, locale) : null;
  const primaryTrain = route.trains[0];
  const backupTrain = route.trains[1];
  const walkMin = route.origin_station.walk_time_min;

  const otherRoutes = routes
    .map((r, idx) => ({ route: r, idx }))
    .filter(({ idx }) => idx !== selectedIndex);

  const activeDelay =
    route.delays.find((d) => d.category === 'SUSPENDED' || d.category === 'DELAYS') ?? route.delays[0];

  // Exact Arrive-By deadline deltas & proportional bar geometry
  const targetEpoch = lb.target_arrival_epoch;
  const estEpoch = lb.estimated_arrival_epoch;
  const backupEpoch = lb.backup_arrival_epoch;

  const estDeltaMin =
    targetEpoch != null && estEpoch != null ? Math.round((targetEpoch - estEpoch) / 60) : null;
  const backupDeltaMin =
    targetEpoch != null && backupEpoch != null ? Math.round((targetEpoch - backupEpoch) / 60) : null;

  const primaryMeets = estDeltaMin === null ? true : estDeltaMin >= 0;
  const backupMeets = backupDeltaMin === null ? lb.backup_meets_target ?? true : backupDeltaMin >= 0;

  const arriveBar = (() => {
    if (!isArriveBy || targetEpoch == null || estEpoch == null) return null;
    const bEpoch = backupEpoch ?? estEpoch + Math.max(4, lb.missed_train_slip_min) * 60;
    const minE = Math.min(estEpoch, targetEpoch) - 900;
    const maxE = Math.max(targetEpoch, bEpoch, estEpoch) + 240;
    const span = Math.max(600, maxE - minE);
    const pct = (e: number) => Math.max(8, Math.min(95, ((e - minE) / span) * 100));
    const estPct = pct(estEpoch);
    const bPct = Math.max(estPct + 5, Math.min(96, pct(bEpoch)));
    const tPct = pct(targetEpoch);
    const color = backupMeets ? 'var(--emerald)' : primaryMeets ? 'var(--amber)' : 'var(--crimson)';
    return { estPct, bPct, tPct, color };
  })();

  // Leave-Now visual proportional shift between catching next train vs missing it
  const slipMin =
    backupTrain && primaryTrain
      ? Math.max(1, backupTrain.minutes_away - primaryTrain.minutes_away)
      : Math.max(0, lb.missed_train_slip_min);
  const backupMinAway = backupTrain
    ? backupTrain.minutes_away
    : primaryTrain
      ? primaryTrain.minutes_away + slipMin
      : null;

  return (
    <div className="space-y-3">
      {/* The Single Scannable Hero Answer Card */}
      <section
        className="rounded-2xl p-4.5 space-y-3.5"
        style={{ background: 'var(--surface-solid)', border: '1px solid var(--line-strong)' }}
      >
        {/* 1. Hero Time + Single Secondary Metric (zero duplication) */}
        <div>
          <div className="text-[10.5px] font-bold uppercase tracking-widest text-[var(--ink-muted)]">
            {isArriveBy
              ? leaveNowLabel
                ? t(locale, 'walkOutNow')
                : t(locale, 'leaveAt')
              : t(locale, 'arrivesAt')}
          </div>

          <div className="flex items-baseline gap-2.5 mt-1 flex-wrap">
            <span className="font-mono-num text-[36px] font-bold tracking-tight leading-none">
              {isArriveBy
                ? leaveNowLabel
                  ? t(locale, 'now')
                  : lb.leave_by_time
                : lb.estimated_arrival_time}
            </span>
            <span className="text-[13px] font-semibold font-mono-num" style={{ color: 'var(--ink-secondary)' }}>
              {isArriveBy ? relLeave ?? `${route.time_breakdown.total_min}m` : `${route.time_breakdown.total_min} min`}
            </span>
          </div>
        </div>

        {/* 2. Compact Corridor Row */}
        <div
          className="flex items-center justify-between gap-2 pt-3"
          style={{ borderTop: '1px solid var(--line)' }}
        >
          <div className="flex items-center gap-1.5 min-w-0">
            {route.segments.map((seg, idx) => (
              <span key={`${seg.line}-${idx}`} className="inline-flex items-center gap-1 shrink-0">
                {idx > 0 && <ArrowRight className="w-3 h-3 text-[var(--ink-muted)]" />}
                <SubwayBullet line={seg.line} size="sm" />
              </span>
            ))}
            <span className="text-[13px] font-semibold truncate ml-0.5" style={{ color: 'var(--ink)' }}>
              {route.origin_station.name}
            </span>
          </div>

          <span className="text-[11.5px] font-medium shrink-0 text-[var(--ink-muted)]">
            {route.transfer_count === 0
              ? t(locale, 'direct')
              : `${route.transfer_count} ${route.transfer_count === 1 ? t(locale, 'transfer') : t(locale, 'transfers')}`}
          </span>
        </div>

        {/* 3. Glanceable 2-Row Outcome Table (Zero Prose, Shows Exact Effect!) */}
        <div
          className="rounded-xl overflow-hidden"
          style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
        >
          {isArriveBy ? (
            <>
              {/* Row A: Expected Arrival */}
              <div className="px-3 py-2 flex items-center justify-between gap-2 text-[12px]">
                <span className="inline-flex items-center gap-1.5 text-[var(--ink-secondary)] font-medium">
                  <span
                    className="w-2 h-2 rounded-full shrink-0"
                    style={{ background: primaryMeets ? 'var(--emerald)' : 'var(--crimson)' }}
                  />
                  <span>{t(locale, 'expected')}</span>
                </span>
                <div className="flex items-center gap-2 font-mono-num">
                  <strong style={{ color: 'var(--ink)' }}>{lb.estimated_arrival_time}</strong>
                  {estDeltaMin !== null && (
                    <span
                      className="text-[11px] font-semibold min-w-[54px] text-right"
                      style={{ color: primaryMeets ? 'var(--ink-muted)' : 'var(--crimson)' }}
                    >
                      {estDeltaMin >= 0
                        ? `${estDeltaMin}m ${t(locale, 'earlyWord')}`
                        : `+${Math.abs(estDeltaMin)}m ${t(locale, 'lateWord')}`}
                    </span>
                  )}
                </div>
              </div>

              {/* Row B: If Missed -> Backup Arrival */}
              {lb.backup_arrival_time && (
                <div
                  className="px-3 py-2 flex items-center justify-between gap-2 text-[12px]"
                  style={{ borderTop: '1px solid var(--line)' }}
                >
                  <span className="inline-flex items-center gap-1.5 text-[var(--ink-secondary)] font-medium">
                    <span
                      className="w-2 h-2 rounded-full shrink-0"
                      style={{
                        border: `2px solid ${backupMeets ? 'var(--emerald)' : 'var(--amber)'}`,
                        background: 'var(--surface-solid)',
                      }}
                    />
                    <span>{t(locale, 'ifMissed')}</span>
                  </span>
                  <div className="flex items-center gap-2 font-mono-num">
                    <strong style={{ color: 'var(--ink)' }}>{lb.backup_arrival_time}</strong>
                    {backupDeltaMin !== null && (
                      <span
                        className="text-[11px] font-bold px-1.5 py-0.5 rounded min-w-[54px] text-center"
                        style={{
                          background: backupMeets ? 'var(--emerald-soft)' : 'var(--amber-soft)',
                          color: backupMeets ? 'var(--emerald)' : 'var(--amber)',
                        }}
                      >
                        {backupDeltaMin > 0
                          ? `${backupDeltaMin}m ${t(locale, 'earlyWord')}`
                          : backupDeltaMin === 0
                            ? t(locale, 'onTime')
                            : `+${Math.abs(backupDeltaMin)}m ${t(locale, 'lateWord')}`}
                      </span>
                    )}
                  </div>
                </div>
              )}

              {/* Subtle 14px Deadline Bar showing the gap visually */}
              {arriveBar && (
                <div
                  className="px-3 py-1.5 flex items-center gap-2"
                  style={{ borderTop: '1px solid var(--line)', background: 'var(--surface-solid)' }}
                >
                  <div className="relative flex-1 h-3 flex items-center" aria-hidden="true">
                    <div className="w-full h-1 rounded-full" style={{ background: 'var(--surface-hover)' }} />
                    <div
                      className="absolute h-1 rounded-full"
                      style={{
                        left: `${arriveBar.estPct}%`,
                        width: `${Math.max(3, arriveBar.bPct - arriveBar.estPct)}%`,
                        background: arriveBar.color,
                        opacity: 0.45,
                      }}
                    />
                    <div
                      className="absolute top-0 bottom-0 w-[2px] rounded-full"
                      style={{ left: `${arriveBar.tPct}%`, background: 'var(--ink)' }}
                    />
                    <div
                      className="absolute w-2 h-2 rounded-full -translate-x-1/2"
                      style={{ left: `${arriveBar.estPct}%`, background: arriveBar.color }}
                    />
                    <div
                      className="absolute w-2 h-2 rounded-full -translate-x-1/2"
                      style={{
                        left: `${arriveBar.bPct}%`,
                        background: 'var(--surface-solid)',
                        border: `2px solid ${arriveBar.color}`,
                      }}
                    />
                  </div>
                  <span className="font-mono-num text-[10px] font-bold shrink-0 text-[var(--ink-muted)]">
                    {lb.target_arrival_time}
                  </span>
                </div>
              )}
            </>
          ) : (
            /* Leave Now Mode: Pure Neutral 2-Row Schedule -> Effect Comparison (No Fake Green!) */
            <>
              <div className="px-3 py-2.5 flex items-center justify-between gap-2 text-[12px]">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="font-semibold" style={{ color: 'var(--ink)' }}>
                    {t(locale, 'nextTrain')}
                  </span>
                  {primaryTrain && (
                    <span className="font-mono-num font-bold" style={{ color: 'var(--ink)' }}>
                      {primaryTrain.minutes_away === 0 ? t(locale, 'now') : `${primaryTrain.minutes_away}m`}
                    </span>
                  )}
                  <span className="text-[11px] text-[var(--ink-muted)] truncate">
                    ({walkMin}m {t(locale, 'walk')})
                  </span>
                </div>
                <div className="flex items-center gap-1.5 font-mono-num shrink-0">
                  <ArrowRight className="w-3 h-3 text-[var(--ink-muted)]" />
                  <strong className="text-[13px]" style={{ color: 'var(--ink)' }}>
                    {lb.estimated_arrival_time}
                  </strong>
                </div>
              </div>

              {lb.backup_arrival_time && (
                <div
                  className="px-3 py-2 flex items-center justify-between gap-2 text-[12px]"
                  style={{ borderTop: '1px solid var(--line)', color: 'var(--ink-secondary)' }}
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="font-medium">{t(locale, 'ifMissed')}</span>
                    {backupMinAway !== null && (
                      <span className="font-mono-num font-semibold text-[var(--ink-muted)]">
                        {backupMinAway}m
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5 font-mono-num shrink-0">
                    <ArrowRight className="w-3 h-3 text-[var(--ink-muted)]" />
                    <strong style={{ color: 'var(--ink)' }}>{lb.backup_arrival_time}</strong>
                    {slipMin > 0 && (
                      <span
                        className="text-[10.5px] font-bold px-1.5 py-0.5 rounded"
                        style={{
                          background: slipMin >= 10 ? 'var(--amber-soft)' : 'var(--surface-hover)',
                          color: slipMin >= 10 ? 'var(--amber)' : 'var(--ink-secondary)',
                        }}
                      >
                        +{slipMin}m
                      </span>
                    )}
                  </div>
                </div>
              )}
            </>
          )}
        </div>

        {/* Single quiet alert note ONLY if THIS selected corridor has an active notice */}
        {activeDelay && (
          <div className="flex items-center gap-1.5 text-[11.5px] font-medium" style={{ color: 'var(--amber)' }}>
            <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
            <span className="truncate">
              {activeDelay.line}: {activeDelay.status}
            </span>
          </div>
        )}

        {/* 4. One Clear Primary CTA */}
        <button
          type="button"
          onClick={onTrack}
          className="w-full h-10.5 rounded-xl text-[13px] font-semibold inline-flex items-center justify-center gap-2 cursor-pointer transition-opacity hover:opacity-90"
          style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
        >
          <Play className="w-3.5 h-3.5 fill-current" />
          <span>{t(locale, 'startTracking')}</span>
        </button>

        {/* 5. Quiet Progressive Disclosure Footer */}
        <div
          className="pt-2.5 flex items-center justify-between gap-2 text-[12px] font-semibold"
          style={{ borderTop: '1px solid var(--line)' }}
        >
          <button
            type="button"
            onClick={onInspect}
            className="inline-flex items-center gap-0.5 hover:opacity-75 cursor-pointer"
            style={{ color: 'var(--ink)' }}
          >
            <span>{t(locale, 'viewSteps')}</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </button>

          {otherRoutes.length > 0 && (
            <button
              type="button"
              onClick={() => setShowAlternatives((v) => !v)}
              aria-expanded={showAlternatives}
              className="inline-flex items-center gap-1 hover:opacity-75 cursor-pointer"
              style={{ color: 'var(--ink-secondary)' }}
            >
              <span>
                {showAlternatives
                  ? t(locale, 'hideRoutes')
                  : `${otherRoutes.length} ${otherRoutes.length === 1 ? t(locale, 'otherRoute') : t(locale, 'otherRoutes')}`}
              </span>
              {showAlternatives ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
            </button>
          )}
        </div>
      </section>

      {/* Collapsible Compact Alternative Route Rows */}
      {showAlternatives && otherRoutes.length > 0 && (
        <div className="space-y-1.5">
          {otherRoutes.map(({ route: alt, idx }) => {
            const altLabel = alt.strategy_badges[0]
              ? translateStrategyBadge(locale, alt.strategy_badges[0])
              : alt.transfer_count === 0
                ? t(locale, 'direct')
                : `${alt.transfer_count} ${alt.transfer_count === 1 ? t(locale, 'transfer') : t(locale, 'transfers')}`;

            return (
              <button
                key={alt.id}
                type="button"
                onClick={() => {
                  onSelect(idx);
                  setShowAlternatives(false);
                }}
                className="w-full rounded-xl px-3.5 py-2.5 flex items-center justify-between gap-3 cursor-pointer transition-colors hover:bg-[var(--surface-hover)] text-left"
                style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
              >
                <div className="flex items-center gap-2 min-w-0">
                  <div className="flex items-center gap-1 shrink-0">
                    {alt.segments.map((seg, sIdx) => (
                      <span key={`${seg.line}-${sIdx}`} className="inline-flex items-center gap-0.5">
                        {sIdx > 0 && <ArrowRight className="w-3 h-3 text-[var(--ink-muted)]" />}
                        <SubwayBullet line={seg.line} size="xs" />
                      </span>
                    ))}
                  </div>
                  <div className="min-w-0">
                    <div className="text-[12.5px] font-semibold truncate" style={{ color: 'var(--ink)' }}>
                      {altLabel}
                      {alt.delays.length > 0 && (
                        <span
                          className="ml-1.5 inline-block w-1.5 h-1.5 rounded-full align-middle"
                          style={{ background: 'var(--amber)' }}
                        />
                      )}
                    </div>
                    <div className="text-[11px] truncate text-[var(--ink-muted)]">
                      {alt.origin_station.name} · {alt.time_breakdown.total_min}m
                    </div>
                  </div>
                </div>

                <div className="text-right shrink-0">
                  <div className="font-mono-num text-[13px] font-bold" style={{ color: 'var(--ink)' }}>
                    {isArriveBy
                      ? `${t(locale, 'leave')} ${alt.leave_by.leave_by_time === 'Now' ? t(locale, 'now') : alt.leave_by.leave_by_time}`
                      : `${alt.time_breakdown.total_min} min`}
                  </div>
                  <div className="font-mono-num text-[10.5px] text-[var(--ink-muted)]">
                    {t(locale, 'arrives')} {alt.leave_by.estimated_arrival_time}
                  </div>
                </div>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
