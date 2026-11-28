import { useState } from 'react';
import {
  Accessibility,
  AlertTriangle,
  ArrowLeft,
  ArrowRightLeft,
  ChevronDown,
  ChevronRight,
  Clock,
  Footprints,
  MapPin,
  Play,
  ShieldCheck,
} from 'lucide-react';
import { t } from '../../lib/i18n';
import { formatDistance } from '../../lib/mta';
import { useAppStore, useMapInteraction } from '../../store/useAppStore';
import type { RouteOption } from '../../types/api';
import { ReliabilityRing } from '../common/ReliabilityRing';
import { SubwayBullet } from '../common/SubwayBullet';
import { ArrivalEnvelopeBar } from './ArrivalEnvelopeBar';

interface RouteDetailViewProps {
  route: RouteOption;
  onBack: () => void;
  onStartTracking: () => void;
}

export function RouteDetailView({ route, onBack, onStartTracking }: RouteDetailViewProps) {
  const { locale, openStation } = useAppStore();
  const { setHoveredLegIndex, focusMapOnCoords } = useMapInteraction();
  const [expandedLegs, setExpandedLegs] = useState<Record<number, boolean>>({});
  const isFutureArriveBy = route.leave_by.mode === 'arrive_by' && route.leave_by.leave_by_time !== 'Now';

  const toggleStops = (idx: number) => {
    setExpandedLegs((prev) => ({ ...prev, [idx]: !prev[idx] }));
  };

  return (
    <div className="flex flex-col gap-3">
      {/* Back header */}
      <div className="flex items-center justify-between gap-2 pb-2.5" style={{ borderBottom: '1px solid var(--line)' }}>
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-1.5 text-[12.5px] font-semibold hover:opacity-75 cursor-pointer"
          style={{ color: 'var(--ink)' }}
        >
          <ArrowLeft className="w-4 h-4" />
          <span>{t(locale, 'allRoutes')}</span>
        </button>
        <div className="flex items-center gap-2">
          <span className="font-mono-num text-[14px] font-bold">{route.time_breakdown.total_min} min</span>
          <ReliabilityRing score={route.reliability_score} size={30} />
        </div>
      </div>

      {/* Leave-By, Arrival Envelope & Reliability Breakdown Box */}
      <div className="rounded-xl p-3 space-y-2.5" style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}>
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 text-[12px] font-semibold">
            <Clock className="w-3.5 h-3.5 text-[var(--ink-muted)]" />
            <span>
              {t(locale, 'leave')}{' '}
              <strong className="font-mono-num">
                {route.leave_by.leave_by_time === 'Now' ? t(locale, 'now') : route.leave_by.leave_by_time}
              </strong>
              {' → '}
              {t(locale, 'arrives')} <strong className="font-mono-num">{route.leave_by.estimated_arrival_time}</strong>
            </span>
          </div>
        </div>

        <ArrivalEnvelopeBar route={route} locale={locale} />

        {/* Primary CTA: Launch Live Departure Companion */}
        <button
          type="button"
          onClick={onStartTracking}
          className="w-full h-9 rounded-lg text-[12.5px] font-semibold inline-flex items-center justify-center gap-1.5 cursor-pointer transition-opacity hover:opacity-90"
          style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
        >
          <Play className="w-3.5 h-3.5 fill-current" />
          <span>{t(locale, 'startTracking')}</span>
        </button>

        {/* Transparent Reliability Score Factor Breakdown */}
        <div className="pt-2 space-y-1.5" style={{ borderTop: '1px solid var(--line)' }}>
          <div className="flex items-center justify-between text-[10.5px] font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
            <span className="inline-flex items-center gap-1">
              <ShieldCheck className="w-3 h-3" />
              <span>{t(locale, 'reliabilityBreakdown')}</span>
            </span>
            <span className="font-mono-num" style={{ color: 'var(--ink)' }}>
              {route.reliability_score}/100
            </span>
          </div>
          <div className="flex flex-wrap gap-1">
            {route.reliability_reasons.map((reason) => (
              <span
                key={reason}
                className="text-[10.5px] px-2 py-0.5 rounded-md font-medium"
                style={{
                  background: 'var(--surface-solid)',
                  border: '1px solid var(--line)',
                  color: 'var(--ink-secondary)',
                }}
              >
                {reason}
              </span>
            ))}
          </div>
        </div>
      </div>

      {/* Step 1: Walk to Origin Entrance */}
      <div
        onClick={() => focusMapOnCoords(route.origin_station.walk_geometry)}
        className="rounded-xl p-3 cursor-pointer transition-colors hover:bg-[var(--surface-hover)]"
        style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
      >
        <div className="flex items-start gap-2.5">
          <div
            className="w-7 h-7 rounded-full flex items-center justify-center shrink-0 mt-0.5"
            style={{ background: 'var(--emerald-soft)', color: 'var(--emerald)' }}
          >
            <Footprints className="w-3.5 h-3.5" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="text-[13px] font-semibold">
              {t(locale, 'walkTo')}{' '}
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  openStation(route.origin_station.id);
                }}
                className="underline decoration-dotted hover:opacity-75 cursor-pointer"
              >
                {route.origin_station.name}
              </button>
            </div>
            <div className="text-[11.5px] mt-0.5" style={{ color: 'var(--ink-secondary)' }}>
              {route.origin_station.walk_time_min} min ({formatDistance(route.origin_station.walk_distance_m)}) ·{' '}
              {route.origin_station.entrance_description}
            </div>
          </div>
        </div>
      </div>

      {/* Subway Legs */}
      {route.segments.map((seg, idx) => {
        const primary = idx === 0 ? route.trains[0] : undefined;
        const expanded = Boolean(expandedLegs[idx]);
        return (
          <div key={`${seg.line}-${idx}`} className="flex flex-col gap-2">
            {idx > 0 && (
              <div
                className="rounded-lg px-3 py-2 flex items-center gap-2 text-[12px]"
                style={{ background: 'var(--amber-soft)', color: 'var(--amber)' }}
              >
                <ArrowRightLeft className="w-3.5 h-3.5 shrink-0" />
                <span className="font-semibold">
                  {t(locale, 'transferAt')} {seg.from_station} (~{seg.transfer_min || 3} min)
                </span>
              </div>
            )}

            <div
              onMouseEnter={() => setHoveredLegIndex(idx)}
              onMouseLeave={() => setHoveredLegIndex(null)}
              onClick={() => focusMapOnCoords(seg.geometry)}
              className="rounded-xl p-3 cursor-pointer transition-colors hover:bg-[var(--surface-hover)]"
              style={{
                background: 'var(--surface-muted)',
                border: '1px solid var(--line)',
                borderLeft: `3px solid ${seg.color}`,
              }}
            >
              <div className="flex items-start gap-2.5">
                <SubwayBullet line={seg.line} size="md" />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <div className="text-[13px] font-semibold leading-snug">
                      {seg.from_station} → {seg.to_station}
                    </div>
                    <span className="font-mono-num text-[12px] font-bold shrink-0">{seg.duration_min}m</span>
                  </div>
                  <div className="text-[11.5px] mt-0.5" style={{ color: 'var(--ink-secondary)' }}>
                    {seg.direction_label} · {seg.stop_count}{' '}
                    {seg.stop_count === 1 ? t(locale, 'stop') : t(locale, 'stops')}
                    {seg.alternative_lines.length > 0 &&
                      ` · ${t(locale, 'orWord')} ${seg.alternative_lines.join(', ')}`}
                  </div>

                  {idx === 0 &&
                    (isFutureArriveBy ? (
                      <div
                        className="mt-1.5 inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] font-semibold font-mono-num"
                        style={{ background: 'var(--emerald-soft)', color: 'var(--emerald)' }}
                      >
                        {t(locale, 'targetDeparture')} {route.leave_by.leave_by_time} · ~{route.headway.avg_gap_min}m{' '}
                        {t(locale, 'avgHeadway').toLowerCase()}
                      </div>
                    ) : (
                      primary && (
                        <div
                          className="mt-1.5 inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] font-semibold font-mono-num"
                          style={{ background: 'var(--emerald-soft)', color: 'var(--emerald)' }}
                        >
                          {t(locale, 'departsIn')}{' '}
                          {primary.minutes_away === 0 ? t(locale, 'now') : `${primary.minutes_away} min`} (
                          {primary.arrival_time})
                        </div>
                      )
                    ))}

                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      toggleStops(idx);
                    }}
                    className="mt-2 inline-flex items-center gap-1 text-[11px] font-semibold cursor-pointer"
                    style={{ color: 'var(--ink-secondary)' }}
                  >
                    {expanded ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                    <span>
                      {expanded
                        ? t(locale, 'hideStops')
                        : `${t(locale, 'showStopsPrefix')} ${seg.stops.length} ${t(locale, 'stops')}`}
                    </span>
                  </button>

                  {expanded && (
                    <ol className="mt-2 pl-2 space-y-1.5" style={{ borderLeft: `2px solid ${seg.color}` }}>
                      {seg.stops.map((st) => (
                        <li key={st.gtfs_stop_id} className="text-[11.5px]">
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              openStation(st.id);
                            }}
                            className="hover:underline cursor-pointer text-left"
                            style={{ color: 'var(--ink)' }}
                          >
                            {st.name}
                          </button>
                        </li>
                      ))}
                    </ol>
                  )}
                </div>
              </div>
            </div>
          </div>
        );
      })}

      {/* Final Walk to Destination */}
      <div
        onClick={() => focusMapOnCoords(route.destination_station.walk_geometry)}
        className="rounded-xl p-3 cursor-pointer transition-colors hover:bg-[var(--surface-hover)]"
        style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
      >
        <div className="flex items-start gap-2.5">
          <div
            className="w-7 h-7 rounded-full flex items-center justify-center shrink-0 mt-0.5"
            style={{ background: 'var(--crimson-soft)', color: 'var(--crimson)' }}
          >
            <MapPin className="w-3.5 h-3.5" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="text-[13px] font-semibold">{t(locale, 'walkToDest')}</div>
            <div className="text-[11.5px] mt-0.5" style={{ color: 'var(--ink-secondary)' }}>
              {t(locale, 'exit')} {route.destination_station.name} ({route.destination_station.entrance_description}) ·{' '}
              {route.destination_station.walk_time_min} min ({formatDistance(route.destination_station.walk_distance_m)})
            </div>
          </div>
        </div>
      </div>

      {/* Active Alerts & Elevator Outages on Route */}
      {(route.delays.length > 0 || route.elevator_alerts.length > 0) && (
        <div className="space-y-2 pt-1">
          {route.delays.map((d, i) => (
            <div
              key={`${d.line}-${i}`}
              className="rounded-lg p-2.5 text-[11.5px]"
              style={{
                background: d.severity === 'error' ? 'var(--crimson-soft)' : 'var(--amber-soft)',
                border: '1px solid var(--line)',
              }}
            >
              <div className="flex items-center gap-1.5 font-semibold mb-1">
                <SubwayBullet line={d.line} size="xs" />
                <AlertTriangle className="w-3.5 h-3.5" />
                <span>{d.status}</span>
              </div>
              <p style={{ color: 'var(--ink)' }}>{d.header}</p>
            </div>
          ))}

          {route.elevator_alerts.map((e) => (
            <div
              key={e.equipment}
              className="rounded-lg p-2.5 text-[11.5px]"
              style={{ background: 'var(--crimson-soft)', border: '1px solid var(--line)' }}
            >
              <div className="flex items-center gap-1.5 font-semibold">
                <Accessibility className="w-3.5 h-3.5 text-[var(--crimson)]" />
                <span>
                  {e.station} — Elevator {e.equipment}
                </span>
              </div>
              <p className="mt-0.5" style={{ color: 'var(--ink-secondary)' }}>
                {e.serving} ({e.reason})
              </p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
