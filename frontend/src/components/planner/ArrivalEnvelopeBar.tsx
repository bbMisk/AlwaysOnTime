import { t, type Locale } from '../../lib/i18n';
import type { RouteOption } from '../../types/api';

interface ArrivalEnvelopeBarProps {
  route: RouteOption;
  locale: Locale;
}

/** Signature AlwaysOnTime visual: expected arrival vs missed-train backup against the hard deadline. */
export function ArrivalEnvelopeBar({ route, locale }: ArrivalEnvelopeBarProps) {
  const lb = route.leave_by;
  const isArriveBy = lb.mode === 'arrive_by' && lb.target_arrival_epoch !== null && lb.estimated_arrival_epoch !== null;

  if (isArriveBy) {
    const leaveEpoch = lb.leave_by_epoch ?? lb.estimated_arrival_epoch! - route.time_breakdown.total_min * 60;
    const estEpoch = lb.estimated_arrival_epoch!;
    const backupEpoch = lb.backup_arrival_epoch ?? estEpoch + Math.max(4, lb.missed_train_slip_min) * 60;
    const targetEpoch = lb.target_arrival_epoch!;

    const maxEpoch = Math.max(targetEpoch, backupEpoch, estEpoch) + 180;
    const minEpoch = Math.min(leaveEpoch, estEpoch - 600);
    const span = Math.max(600, maxEpoch - minEpoch);

    const pct = (epoch: number) => Math.max(6, Math.min(96, ((epoch - minEpoch) / span) * 100));
    const estPct = pct(estEpoch);
    const backupPct = Math.max(estPct + 4, Math.min(97, pct(backupEpoch)));
    const targetPct = pct(targetEpoch);

    const primaryMeets = estEpoch <= targetEpoch;
    const backupMeets = backupEpoch <= targetEpoch;
    const toneColor = backupMeets ? 'var(--emerald)' : primaryMeets ? 'var(--amber)' : 'var(--crimson)';
    const toneSoft = backupMeets ? 'var(--emerald-soft)' : primaryMeets ? 'var(--amber-soft)' : 'var(--crimson-soft)';

    const backupDiffMin = Math.round((targetEpoch - backupEpoch) / 60);

    return (
      <div className="space-y-1.5">
        {/* Visual arrival timeline bar */}
        <div className="relative h-5 flex items-center" aria-hidden="true">
          {/* Base rail */}
          <div className="w-full h-1.5 rounded-full overflow-hidden" style={{ background: 'var(--surface-hover)' }}>
            {/* Travel fill up to expected arrival */}
            <div
              className="h-full rounded-l-full"
              style={{ width: `${estPct}%`, background: toneColor, opacity: 0.78 }}
            />
          </div>

          {/* Missed-train slip band between primary and backup */}
          <div
            className="absolute h-2 rounded-r-full"
            style={{
              left: `${estPct}%`,
              width: `${Math.max(2, backupPct - estPct)}%`,
              background: toneSoft,
              borderTop: `1.5px dashed ${toneColor}`,
              borderBottom: `1.5px dashed ${toneColor}`,
            }}
          />

          {/* Hard deadline tick */}
          <div
            className="absolute top-0 bottom-0 w-[2px] rounded-full"
            style={{ left: `${targetPct}%`, background: 'var(--ink)' }}
          />

          {/* Primary expected arrival dot */}
          <div
            className="absolute w-2.5 h-2.5 rounded-full -translate-x-1/2"
            style={{
              left: `${estPct}%`,
              background: toneColor,
              boxShadow: '0 0 0 2px var(--surface-solid)',
            }}
          />

          {/* Missed-train backup arrival ring */}
          <div
            className="absolute w-2.5 h-2.5 rounded-full -translate-x-1/2"
            style={{
              left: `${backupPct}%`,
              background: 'var(--surface-solid)',
              border: `2px solid ${toneColor}`,
            }}
          />
        </div>

        {/* Crisp 3-point legend */}
        <div className="flex items-center justify-between gap-2 text-[10.5px] leading-tight">
          <span style={{ color: 'var(--ink-secondary)' }}>
            <span className="inline-block w-1.5 h-1.5 rounded-full mr-1 align-middle" style={{ background: toneColor }} />
            {t(locale, 'expected')}{' '}
            <strong className="font-mono-num" style={{ color: 'var(--ink)' }}>
              {lb.estimated_arrival_time}
            </strong>
          </span>

          <span style={{ color: toneColor }} className="font-medium">
            {t(locale, 'ifMissed')}{' '}
            <strong className="font-mono-num">{lb.backup_arrival_time ?? lb.estimated_arrival_time}</strong>
            {backupDiffMin >= 0 ? (
              <span className="opacity-85"> ({backupDiffMin === 0 ? t(locale, 'onTime') : `-${backupDiffMin}m`})</span>
            ) : (
              <span className="opacity-95"> (+{Math.abs(backupDiffMin)}m)</span>
            )}
          </span>
        </div>
      </div>
    );
  }

  // Leave Now mode: proportional Walk / Wait / Subway bar colored by actual MTA lines
  const { walking_min, wait_min, subway_min, total_min } = route.time_breakdown;
  const denom = Math.max(1, total_min);
  const origWalkPct = (route.origin_station.walk_time_min / denom) * 100;
  const waitPct = (wait_min / denom) * 100;
  const destWalkPct = (route.destination_station.walk_time_min / denom) * 100;
  const subwayTotal = Math.max(1, route.segments.reduce((acc, s) => acc + s.duration_min, 0));
  const subwaySharePct = Math.max(15, 100 - origWalkPct - waitPct - destWalkPct);

  return (
    <div className="space-y-1.5">
      <div className="flex h-2 w-full rounded-full overflow-hidden gap-[1.5px]" aria-hidden="true">
        {origWalkPct > 0 && (
          <div style={{ width: `${origWalkPct}%`, background: 'var(--ink-muted)', opacity: 0.45 }} />
        )}
        {waitPct > 0 && (
          <div style={{ width: `${waitPct}%`, background: 'var(--amber)', opacity: 0.55 }} />
        )}
        {route.segments.map((seg, i) => (
          <div
            key={`${seg.line}-${i}`}
            style={{
              width: `${(seg.duration_min / subwayTotal) * subwaySharePct}%`,
              background: seg.color,
            }}
          />
        ))}
        {destWalkPct > 0 && (
          <div style={{ width: `${destWalkPct}%`, background: 'var(--ink-muted)', opacity: 0.45 }} />
        )}
      </div>

      <div className="flex items-center justify-between gap-2 text-[10.5px]" style={{ color: 'var(--ink-secondary)' }}>
        <span>
          {walking_min}m {t(locale, 'walk')} · {subway_min}m rail
        </span>
        {lb.backup_arrival_time && (
          <span style={{ color: 'var(--ink-muted)' }}>
            {t(locale, 'ifMissed')}{' '}
            <strong className="font-mono-num" style={{ color: 'var(--ink)' }}>
              {lb.backup_arrival_time}
            </strong>
            {lb.missed_train_slip_min > 0 && ` (+${lb.missed_train_slip_min}m)`}
          </span>
        )}
      </div>
    </div>
  );
}
