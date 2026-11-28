import { useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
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

function relativeTimePhrase(leaveEpoch: number | null, locale: Locale): string | null {
  if (!leaveEpoch) return null;
  const diffMin = Math.round((leaveEpoch * 1000 - Date.now()) / 60_000);
  if (diffMin <= 1) return null;
  if (diffMin < 60) {
    return locale === 'es' ? `en ${diffMin} minutos` : `in ${diffMin} minute${diffMin === 1 ? '' : 's'}`;
  }
  const hrs = Math.floor(diffMin / 60);
  const mins = diffMin % 60;
  if (hrs < 5) {
    if (locale === 'es') return mins > 0 ? `en ${hrs} h ${mins} min` : `en ${hrs} h`;
    return mins > 0 ? `in ${hrs} hr ${mins} min` : `in ${hrs} hr`;
  }
  return null;
}

function buildReassurance(route: RouteOption, locale: Locale): {
  tone: 'emerald' | 'amber' | 'crimson';
  text: string;
} {
  const lb = route.leave_by;
  const line = route.segments[0]?.line ?? route.lines_used[0] ?? 'train';

  if (lb.mode === 'arrive_by' && lb.target_arrival_time) {
    const estEpoch = lb.estimated_arrival_epoch;
    const backupEpoch = lb.backup_arrival_epoch;
    const targetEpoch = lb.target_arrival_epoch;
    const primaryMeets = estEpoch != null && targetEpoch != null ? estEpoch <= targetEpoch : true;
    const backupMeets = lb.backup_meets_target ?? true;

    if (backupMeets && lb.backup_arrival_time) {
      return {
        tone: 'emerald',
        text:
          locale === 'es'
            ? `Incluso si pierdes el ${line}, el siguiente tren llega a las ${lb.backup_arrival_time}.`
            : `Even if you miss it, the next ${line} still gets you there by ${lb.backup_arrival_time}.`,
      };
    }

    if (primaryMeets && lb.backup_arrival_time) {
      const lateMin =
        backupEpoch != null && targetEpoch != null
          ? Math.max(1, Math.round((backupEpoch - targetEpoch) / 60))
          : 5;
      return {
        tone: 'amber',
        text:
          locale === 'es'
            ? `A tiempo a las ${lb.estimated_arrival_time}, pero perder tu tren te atrasaría ${lateMin} min (${lb.backup_arrival_time}).`
            : `On time at ${lb.estimated_arrival_time}, but missing your train puts you ${lateMin} min past ${lb.target_arrival_time}.`,
      };
    }

    const lateMin =
      estEpoch != null && targetEpoch != null ? Math.max(1, Math.round((estEpoch - targetEpoch) / 60)) : 0;
    return {
      tone: 'crimson',
      text:
        locale === 'es'
          ? `Tiempo ajustado — llegada más temprana a las ${lb.estimated_arrival_time}${lateMin > 0 ? ` (+${lateMin} min)` : ''}.`
          : `Tight deadline — earliest arrival is ${lb.estimated_arrival_time}${lateMin > 0 ? ` (+${lateMin} min)` : ''}.`,
    };
  }

  // Leave Now mode
  const slip = lb.missed_train_slip_min;
  if (lb.backup_arrival_time) {
    return {
      tone: 'emerald',
      text:
        locale === 'es'
          ? `Tren de respaldo llega a las ${lb.backup_arrival_time}${slip > 0 ? ` (+${slip} min si pierdes este)` : ''}.`
          : `Backup ${line} arrives at ${lb.backup_arrival_time}${slip > 0 ? ` (+${slip} min if you miss this one)` : ''}.`,
    };
  }
  return {
    tone: 'emerald',
    text:
      locale === 'es'
        ? `Frecuencia promedio cada ~${route.headway.avg_gap_min} min.`
        : `Trains run roughly every ${route.headway.avg_gap_min} min on this line.`,
  };
}

/** Calm Single-Hero-Answer decision view with progressive disclosure for Steps and Other Routes. */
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

  const isArriveBy = route.leave_by.mode === 'arrive_by';
  const leaveNowLabel = route.leave_by.leave_by_time === 'Now';
  const relPhrase = isArriveBy ? relativeTimePhrase(route.leave_by.leave_by_epoch, locale) : null;
  const primaryTrain = route.trains[0];
  const reassurance = buildReassurance(route, locale);

  const toneStyles = {
    emerald: { bg: 'var(--emerald-soft)', fg: 'var(--emerald)' },
    amber: { bg: 'var(--amber-soft)', fg: 'var(--amber)' },
    crimson: { bg: 'var(--crimson-soft)', fg: 'var(--crimson)' },
  }[reassurance.tone];

  const otherRoutes = routes
    .map((r, idx) => ({ route: r, idx }))
    .filter(({ idx }) => idx !== selectedIndex);

  const severeDelay = route.delays.find((d) => d.category === 'SUSPENDED' || d.category === 'DELAYS') ?? route.delays[0];

  return (
    <div className="space-y-3">
      {/* The Single Calm Hero Answer Card */}
      <section
        className="rounded-2xl p-5 space-y-4"
        style={{ background: 'var(--surface-solid)', border: '1px solid var(--line-strong)' }}
      >
        {/* 1. Big Unmistakable Time Decision */}
        <div className="space-y-1">
          <div className="text-[11px] font-bold uppercase tracking-widest text-[var(--ink-muted)]">
            {isArriveBy
              ? leaveNowLabel
                ? t(locale, 'walkOutNow')
                : t(locale, 'leaveAt')
              : t(locale, 'arrivesAt')}
          </div>

          <div className="font-mono-num text-[36px] font-bold tracking-tight leading-none">
            {isArriveBy
              ? leaveNowLabel
                ? t(locale, 'now')
                : route.leave_by.leave_by_time
              : route.leave_by.estimated_arrival_time}
          </div>

          <div className="text-[13px] font-medium pt-0.5" style={{ color: 'var(--ink-secondary)' }}>
            {isArriveBy
              ? relPhrase ?? `${t(locale, 'arrives')} ${route.leave_by.estimated_arrival_time}`
              : `${route.time_breakdown.total_min} min${
                  primaryTrain
                    ? ` · ${primaryTrain.route_id} ${primaryTrain.minutes_away === 0 ? t(locale, 'now') : `${primaryTrain.minutes_away}m`}`
                    : ''
                }`}
          </div>
        </div>

        {/* 2. Natural One-Line Route Instruction */}
        <div className="space-y-1.5 pt-3" style={{ borderTop: '1px solid var(--line)' }}>
          <div className="flex items-center flex-wrap gap-1.5 text-[13.5px] font-semibold leading-snug">
            <span>{t(locale, 'takeLine')}</span>
            {route.segments.map((seg, idx) => (
              <span key={`${seg.line}-${idx}`} className="inline-flex items-center gap-1">
                {idx > 0 && <ArrowRight className="w-3.5 h-3.5 text-[var(--ink-muted)]" />}
                <SubwayBullet line={seg.line} size="sm" />
              </span>
            ))}
            <span className="font-medium" style={{ color: 'var(--ink-secondary)' }}>
              {t(locale, 'fromWord')}{' '}
              <strong style={{ color: 'var(--ink)' }}>{route.origin_station.name}</strong>
            </span>
          </div>

          <div className="text-[12px]" style={{ color: 'var(--ink-muted)' }}>
            {route.transfer_count === 0
              ? t(locale, 'direct')
              : `${route.transfer_count} ${route.transfer_count === 1 ? t(locale, 'transfer') : t(locale, 'transfers')}`}
            {' · '}
            <span className="font-mono-num">{route.time_breakdown.total_min} min</span>
            {isArriveBy && (
              <>
                {' · '}
                {t(locale, 'arrives')}{' '}
                <span className="font-mono-num">{route.leave_by.estimated_arrival_time}</span>
              </>
            )}
          </div>
        </div>

        {/* 3. Plain-English Safety Net Reassurance */}
        <div
          className="rounded-xl px-3.5 py-2.5 flex items-start gap-2.5 text-[12.5px] leading-snug font-medium"
          style={{ background: toneStyles.bg, color: toneStyles.fg }}
        >
          {reassurance.tone === 'emerald' ? (
            <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
          ) : (
            <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
          )}
          <span>{reassurance.text}</span>
        </div>

        {/* Single quiet alert note ONLY if THIS selected corridor has an active notice */}
        {severeDelay && (
          <div className="flex items-center gap-1.5 text-[11.5px] font-medium" style={{ color: 'var(--amber)' }}>
            <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
            <span className="truncate">
              {severeDelay.line}: {severeDelay.status}
            </span>
          </div>
        )}

        {/* 4. One Clear Primary Action */}
        <button
          type="button"
          onClick={onTrack}
          className="w-full h-11 rounded-xl text-[13.5px] font-semibold inline-flex items-center justify-center gap-2 cursor-pointer transition-opacity hover:opacity-90"
          style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
        >
          <Play className="w-3.5 h-3.5 fill-current" />
          <span>{t(locale, 'startTracking')}</span>
        </button>

        {/* 5. Quiet Progressive-Disclosure Links (Steps · Other Routes) */}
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

      {/* Collapsible Compact Alternative Route Rows (revealed ONLY on request) */}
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
                        <span className="ml-1.5 inline-block w-1.5 h-1.5 rounded-full align-middle" style={{ background: 'var(--amber)' }} />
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
