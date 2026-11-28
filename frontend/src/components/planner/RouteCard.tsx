import { memo } from 'react';
import { AlertTriangle, ArrowRight, CheckCircle2, ChevronRight, Footprints, ShieldCheck, Zap } from 'lucide-react';
import { t, translateStrategyBadge, type Locale } from '../../lib/i18n';
import type { RouteOption } from '../../types/api';
import { ReliabilityRing } from '../common/ReliabilityRing';
import { SubwayBullet } from '../common/SubwayBullet';

interface RouteCardProps {
  route: RouteOption;
  selected: boolean;
  locale: Locale;
  onSelect: () => void;
  onInspect: () => void;
}

function StrategyIcon({ strategy }: { strategy: RouteOption['strategy'] }) {
  if (strategy === 'safest') return <ShieldCheck className="w-3.5 h-3.5 text-[var(--emerald)]" />;
  if (strategy === 'fastest') return <Zap className="w-3.5 h-3.5 text-[var(--amber)]" />;
  if (strategy === 'least_walking') return <Footprints className="w-3.5 h-3.5 text-[var(--ink-secondary)]" />;
  if (strategy === 'contingency') return <AlertTriangle className="w-3.5 h-3.5 text-[var(--crimson)]" />;
  return null;
}

export const RouteCard = memo(function RouteCard({ route, selected, locale, onSelect, onInspect }: RouteCardProps) {
  const primary = route.trains[0];
  const backup = route.trains[1];
  const isArriveBy = route.leave_by.mode === 'arrive_by';
  const isFutureArriveBy = isArriveBy && route.leave_by.leave_by_time !== 'Now';

  const catchTone =
    route.catchability.status === 'comfortable'
      ? 'var(--emerald)'
      : route.catchability.status === 'brisk'
        ? 'var(--ink-secondary)'
        : route.catchability.status === 'tight'
          ? 'var(--amber)'
          : route.catchability.status === 'risk'
            ? 'var(--crimson)'
            : 'var(--ink-muted)';

  return (
    <article
      onClick={onSelect}
      className="rounded-xl p-3.5 cursor-pointer transition-all"
      style={{
        background: selected ? 'var(--surface-solid)' : 'var(--surface-muted)',
        border: selected ? '1.5px solid var(--ink)' : '1px solid var(--line)',
      }}
    >
      {/* Top strategy & confidence row */}
      <div className="flex items-center justify-between gap-2 mb-2.5">
        <div className="flex items-center gap-1.5 flex-wrap min-w-0">
          <StrategyIcon strategy={route.strategy} />
          <span className="text-[12px] font-semibold tracking-tight" style={{ color: 'var(--ink)' }}>
            {route.strategy_badges.map((b) => translateStrategyBadge(locale, b)).join(' · ')}
          </span>
          <span
            className="text-[10.5px] font-medium px-1.5 py-0.5 rounded"
            style={{ background: 'var(--surface-hover)', color: 'var(--ink-secondary)' }}
          >
            {route.transfer_count === 0
              ? t(locale, 'direct')
              : `${route.transfer_count} ${route.transfer_count === 1 ? t(locale, 'transfer') : t(locale, 'transfers')}`}
          </span>
        </div>
        <ReliabilityRing score={route.reliability_score} size={32} />
      </div>

      {/* Primary time & departure hero */}
      <div className="flex items-end justify-between gap-3">
        <div>
          {isArriveBy ? (
            <>
              <div className="flex items-baseline gap-1.5">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
                  {t(locale, 'leave')}
                </span>
                <span className="font-mono-num text-[21px] font-bold tracking-tight leading-none">
                  {route.leave_by.leave_by_time === 'Now' ? t(locale, 'now') : route.leave_by.leave_by_time}
                </span>
              </div>
              <div className="text-[11.5px] mt-1 flex items-center gap-1.5" style={{ color: 'var(--ink-secondary)' }}>
                <span>
                  {t(locale, 'arrives')} <strong className="font-mono-num">{route.leave_by.estimated_arrival_time}</strong>
                </span>
                <span>·</span>
                <span className="font-mono-num">{route.time_breakdown.total_min} min</span>
              </div>
            </>
          ) : (
            <>
              <div className="flex items-baseline gap-1">
                <span className="font-mono-num text-[24px] font-bold tracking-tight leading-none">
                  {route.time_breakdown.total_min}
                </span>
                <span className="text-[12px] font-semibold text-[var(--ink-muted)]">min</span>
              </div>
              <div className="text-[11.5px] mt-1" style={{ color: 'var(--ink-secondary)' }}>
                {t(locale, 'arrives')}{' '}
                <strong className="font-mono-num" style={{ color: 'var(--ink)' }}>
                  {route.leave_by.estimated_arrival_time}
                </strong>
                <span className="text-[var(--ink-muted)]">
                  {' '}· {route.time_breakdown.walking_min}m {t(locale, 'walk')}
                </span>
              </div>
            </>
          )}
        </div>

        {/* Right slot: Buffer/Headway for future Arrive-By, live next train countdown for Leave-Now */}
        {isFutureArriveBy ? (
          <div className="text-right">
            <div className="inline-flex items-center gap-1.5">
              <SubwayBullet line={route.segments[0]?.line ?? route.lines_used[0] ?? 'S'} size="sm" />
              <span className="font-mono-num text-[14px] font-bold leading-none">
                +{route.leave_by.buffer_applied_min}m
              </span>
            </div>
            <div
              className="text-[10.5px] font-medium mt-1"
              style={{ color: route.leave_by.backup_meets_target ? 'var(--emerald)' : 'var(--amber)' }}
            >
              {t(locale, 'bufferLabel')}
            </div>
          </div>
        ) : (
          primary && (
            <div className="text-right">
              <div className="inline-flex items-center gap-1.5">
                <SubwayBullet line={primary.route_id} size="sm" />
                <span className="font-mono-num text-[17px] font-bold leading-none">
                  {primary.minutes_away === 0 ? t(locale, 'now') : `${primary.minutes_away}m`}
                </span>
              </div>
              <div className="text-[10.5px] font-medium mt-1" style={{ color: catchTone }}>
                {route.catchability.label}
              </div>
            </div>
          )
        )}
      </div>

      {/* Multi-leg corridor bar */}
      <div
        className="flex items-center flex-wrap gap-1.5 mt-3 pt-2.5 text-[11.5px]"
        style={{ borderTop: '1px solid var(--line)' }}
      >
        {route.segments.map((seg, idx) => (
          <div key={`${seg.line}-${seg.from_station_id}-${idx}`} className="inline-flex items-center gap-1 min-w-0">
            {idx > 0 && <ArrowRight className="w-3 h-3 text-[var(--ink-muted)] shrink-0" />}
            <SubwayBullet line={seg.line} size="xs" />
            {seg.alternative_lines.slice(0, 2).map((alt) => (
              <SubwayBullet key={alt} line={alt} size="xs" className="opacity-70" />
            ))}
            <span className="font-medium truncate max-w-[148px]" style={{ color: 'var(--ink-secondary)' }}>
              {idx === 0 ? seg.from_station : seg.to_station}
            </span>
          </div>
        ))}
      </div>

      {/* Alert notice (compact) */}
      {route.delays.length > 0 && (
        <div
          className="mt-2 px-2 py-1 rounded text-[11px] font-medium flex items-center gap-1.5"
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

      {/* Footer: Backup train + inline drill-down button */}
      <div
        className="mt-2.5 pt-2 flex items-center justify-between gap-2 text-[11px]"
        style={{ borderTop: '1px solid var(--line)' }}
      >
        <div className="flex items-center gap-1.5 min-w-0" style={{ color: 'var(--ink-muted)' }}>
          {isArriveBy && route.leave_by.backup_arrival_time ? (
            <>
              <CheckCircle2
                className="w-3.5 h-3.5 shrink-0"
                style={{
                  color: route.leave_by.backup_meets_target ? 'var(--emerald)' : 'var(--amber)',
                }}
              />
              <span className="truncate">
                {t(locale, 'backup')} <strong className="font-mono-num">{route.leave_by.backup_arrival_time}</strong>
                {route.leave_by.backup_meets_target ? ` (${t(locale, 'onTime')})` : ''}
              </span>
            </>
          ) : backup ? (
            <>
              <span>{t(locale, 'backup')}</span>
              <SubwayBullet line={backup.route_id} size="xs" />
              <strong className="font-mono-num" style={{ color: 'var(--ink)' }}>
                {backup.minutes_away}m
              </strong>
              <span>({backup.arrival_time})</span>
            </>
          ) : (
            <span>
              {t(locale, 'avgHeadway')} ~{route.headway.avg_gap_min}m
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            onInspect();
          }}
          className="inline-flex items-center gap-0.5 font-semibold hover:underline shrink-0 cursor-pointer"
          style={{ color: 'var(--ink)' }}
        >
          <span>{t(locale, 'steps')}</span>
          <ChevronRight className="w-3.5 h-3.5" />
        </button>
      </div>
    </article>
  );
});
