import { memo } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  ChevronRight,
  Footprints,
  Play,
  ShieldCheck,
  Zap,
} from 'lucide-react';
import { t, translateStrategyBadge, type Locale } from '../../lib/i18n';
import type { RouteOption } from '../../types/api';
import { SubwayBullet } from '../common/SubwayBullet';
import { ArrivalEnvelopeBar } from './ArrivalEnvelopeBar';

interface RouteCardProps {
  route: RouteOption;
  selected: boolean;
  locale: Locale;
  onSelect: () => void;
  onInspect: () => void;
  onTrack: () => void;
}

function StrategyIcon({ strategy }: { strategy: RouteOption['strategy'] }) {
  if (strategy === 'safest') return <ShieldCheck className="w-3.5 h-3.5 text-[var(--emerald)]" />;
  if (strategy === 'fastest') return <Zap className="w-3.5 h-3.5 text-[var(--amber)]" />;
  if (strategy === 'least_walking') return <Footprints className="w-3.5 h-3.5 text-[var(--ink-secondary)]" />;
  if (strategy === 'contingency') return <AlertTriangle className="w-3.5 h-3.5 text-[var(--crimson)]" />;
  return null;
}

function relativeLeaveHint(leaveEpoch: number | null): string | null {
  if (!leaveEpoch) return null;
  const diffMin = Math.round((leaveEpoch * 1000 - Date.now()) / 60_000);
  if (diffMin <= 1) return null;
  if (diffMin < 60) return `in ${diffMin}m`;
  const hrs = Math.floor(diffMin / 60);
  const mins = diffMin % 60;
  if (hrs < 4) return mins > 0 ? `in ${hrs}h ${mins}m` : `in ${hrs}h`;
  return null;
}

export const RouteCard = memo(function RouteCard({
  route,
  selected,
  locale,
  onSelect,
  onInspect,
  onTrack,
}: RouteCardProps) {
  const primary = route.trains[0];
  const isArriveBy = route.leave_by.mode === 'arrive_by';
  const relHint = isArriveBy ? relativeLeaveHint(route.leave_by.leave_by_epoch) : null;

  const confColor =
    route.reliability_score >= 82
      ? 'var(--emerald)'
      : route.reliability_score >= 65
        ? 'var(--amber)'
        : 'var(--crimson)';
  const confSoft =
    route.reliability_score >= 82
      ? 'var(--emerald-soft)'
      : route.reliability_score >= 65
        ? 'var(--amber-soft)'
        : 'var(--crimson-soft)';
  const confLabel =
    route.reliability_score >= 82
      ? t(locale, 'confidenceHigh')
      : route.reliability_score >= 65
        ? t(locale, 'confidenceMed')
        : t(locale, 'confidenceLow');

  return (
    <article
      onClick={onSelect}
      className="rounded-xl p-3.5 cursor-pointer transition-all space-y-2.5"
      style={{
        background: selected ? 'var(--surface-solid)' : 'var(--surface-muted)',
        border: selected ? '1.5px solid var(--ink)' : '1px solid var(--line)',
      }}
    >
      {/* Row 1: Actionable Hero Time + Plain-English Confidence Pill */}
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 flex-wrap mb-1">
            <StrategyIcon strategy={route.strategy} />
            <span className="text-[11.5px] font-semibold tracking-tight" style={{ color: 'var(--ink)' }}>
              {route.strategy_badges.map((b) => translateStrategyBadge(locale, b)).join(' · ')}
            </span>
            <span className="text-[10.5px]" style={{ color: 'var(--ink-muted)' }}>
              ·{' '}
              {route.transfer_count === 0
                ? t(locale, 'direct')
                : `${route.transfer_count} ${route.transfer_count === 1 ? t(locale, 'transfer') : t(locale, 'transfers')}`}
            </span>
          </div>

          {isArriveBy ? (
            <div className="flex items-baseline gap-1.5 flex-wrap">
              <span className="text-[10.5px] font-bold uppercase tracking-wider text-[var(--ink-muted)]">
                {t(locale, 'leave')}
              </span>
              <span className="font-mono-num text-[22px] font-bold tracking-tight leading-none">
                {route.leave_by.leave_by_time === 'Now' ? t(locale, 'now') : route.leave_by.leave_by_time}
              </span>
              {relHint && (
                <span className="text-[11.5px] font-medium text-[var(--ink-muted)] font-mono-num">
                  ({relHint})
                </span>
              )}
              <span className="text-[11.5px] text-[var(--ink-muted)] font-mono-num">
                · {route.time_breakdown.total_min}m
              </span>
            </div>
          ) : (
            <div className="flex items-baseline gap-2 flex-wrap">
              <div className="flex items-baseline gap-1">
                <span className="font-mono-num text-[22px] font-bold tracking-tight leading-none">
                  {route.time_breakdown.total_min}
                </span>
                <span className="text-[12px] font-semibold text-[var(--ink-muted)]">min</span>
              </div>
              <span className="text-[12px]" style={{ color: 'var(--ink-secondary)' }}>
                {t(locale, 'arrives')}{' '}
                <strong className="font-mono-num" style={{ color: 'var(--ink)' }}>
                  {route.leave_by.estimated_arrival_time}
                </strong>
              </span>
              {primary && (
                <span className="text-[11px] font-mono-num font-semibold" style={{ color: 'var(--emerald)' }}>
                  · {primary.route_id} {primary.minutes_away === 0 ? t(locale, 'now') : `${primary.minutes_away}m`}
                </span>
              )}
            </div>
          )}
        </div>

        <span
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold shrink-0 font-mono-num"
          style={{ background: confSoft, color: confColor }}
          title={`${t(locale, 'reliability')}: ${route.reliability_score}/100`}
        >
          <span className="w-1.5 h-1.5 rounded-full" style={{ background: confColor }} />
          <span>{confLabel}</span>
          <span className="opacity-80">{route.reliability_score}</span>
        </span>
      </div>

      {/* Row 2: Visual Arrival-Envelope Timeline */}
      <ArrivalEnvelopeBar route={route} locale={locale} />

      {/* Optional Compact Alert Strip */}
      {route.delays.length > 0 && (
        <div
          className="px-2 py-1 rounded-md text-[11px] font-medium flex items-center gap-1.5"
          style={{
            background: route.delays.some((d) => d.category === 'SUSPENDED')
              ? 'var(--crimson-soft)'
              : 'var(--amber-soft)',
            color: route.delays.some((d) => d.category === 'SUSPENDED')
              ? 'var(--crimson)'
              : 'var(--amber)',
          }}
        >
          <AlertTriangle className="w-3 h-3 shrink-0" />
          <span className="truncate">
            {[...new Set(route.delays.map((d) => `${d.line}: ${d.status}`))].join(' · ')}
          </span>
        </div>
      )}

      {/* Row 3: Corridor Bullets + Actions (Steps / Track) */}
      <div
        className="pt-2 flex items-center justify-between gap-2"
        style={{ borderTop: '1px solid var(--line)' }}
      >
        <div className="flex items-center flex-wrap gap-1 min-w-0">
          {route.segments.map((seg, idx) => (
            <div key={`${seg.line}-${seg.from_station_id}-${idx}`} className="inline-flex items-center gap-1 min-w-0">
              {idx > 0 && <ArrowRight className="w-3 h-3 text-[var(--ink-muted)] shrink-0" />}
              <SubwayBullet line={seg.line} size="xs" />
              {seg.alternative_lines.slice(0, 1).map((alt) => (
                <SubwayBullet key={alt} line={alt} size="xs" className="opacity-65" />
              ))}
              {idx === 0 && (
                <span className="text-[11px] font-medium truncate max-w-[104px]" style={{ color: 'var(--ink-secondary)' }}>
                  {seg.from_station}
                </span>
              )}
            </div>
          ))}
        </div>

        <div className="inline-flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onInspect();
            }}
            className="inline-flex items-center gap-0.5 px-2 py-1 rounded-md text-[11.5px] font-semibold hover:bg-[var(--surface-hover)] cursor-pointer transition-colors"
            style={{ color: 'var(--ink-secondary)' }}
          >
            <span>{t(locale, 'steps')}</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </button>

          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onTrack();
            }}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11.5px] font-semibold cursor-pointer transition-opacity hover:opacity-90"
            style={{
              background: selected ? 'var(--accent)' : 'var(--surface-hover)',
              color: selected ? 'var(--accent-fg)' : 'var(--ink)',
            }}
          >
            <Play className="w-3 h-3 fill-current" />
            <span>{t(locale, 'track')}</span>
          </button>
        </div>
      </div>
    </article>
  );
});
