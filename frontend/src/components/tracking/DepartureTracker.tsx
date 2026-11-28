import { useEffect, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowRight,
  ArrowRightLeft,
  Footprints,
  Radio,
  RotateCcw,
  ShieldCheck,
  SkipForward,
  X,
} from 'lucide-react';
import { api } from '../../api/client';
import { t } from '../../lib/i18n';
import { formatDistance } from '../../lib/mta';
import { useAppStore, useMapInteraction } from '../../store/useAppStore';
import type { RouteOption } from '../../types/api';
import { SubwayBullet } from '../common/SubwayBullet';
import { ArrivalEnvelopeBar } from '../planner/ArrivalEnvelopeBar';

interface DepartureTrackerProps {
  route: RouteOption;
  alternatives: RouteOption[];
  onSwitchRoute: (routeIdx: number) => void;
  onStop: () => void;
}

function formatCountdown(seconds: number): string {
  if (seconds <= 0) return '00:00';
  if (seconds >= 3600) {
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    return `${h}h ${String(m).padStart(2, '0')}m`;
  }
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

export function DepartureTracker({
  route,
  alternatives,
  onSwitchRoute,
  onStop,
}: DepartureTrackerProps) {
  const { locale, openStation } = useAppStore();
  const { setHoveredLegIndex, focusMapOnCoords } = useMapInteraction();
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [missedCount, setMissedCount] = useState(0);

  // Reset missed-train offset if user switches corridors
  useEffect(() => {
    setMissedCount(0);
  }, [route.id]);

  // Smooth 1-second countdown ticker
  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);

  // Poll live boarding station arrivals every 15s for real-time target vs backup watch
  const { data: liveBoard } = useQuery({
    queryKey: ['station-arrivals-track', route.origin_station.id],
    queryFn: () => api.getStationArrivals(route.origin_station.id),
    refetchInterval: 15_000,
    staleTime: 10_000,
  });

  const firstSeg = route.segments[0];
  const allowedLines = useMemo(
    () => new Set([firstSeg?.line, ...(firstSeg?.alternative_lines ?? [])].filter(Boolean)),
    [firstSeg]
  );

  const leaveOffsetMin = useMemo(() => {
    if (!route.leave_by.leave_by_epoch) return 0;
    return Math.max(0, Math.round((route.leave_by.leave_by_epoch - nowMs / 1000) / 60));
  }, [route.leave_by.leave_by_epoch, nowMs]);

  const { liveCatchable, showingLivePreviewOnly } = useMemo(() => {
    const walkMin = route.origin_station.walk_time_min;
    const minBoardMin = Math.max(0, leaveOffsetMin + walkMin - 1);
    if (!liveBoard || !firstSeg) {
      return { liveCatchable: route.trains, showingLivePreviewOnly: false };
    }
    const pool =
      firstSeg.direction === 'N'
        ? liveBoard.northbound
        : firstSeg.direction === 'S'
          ? liveBoard.southbound
          : [...liveBoard.northbound, ...liveBoard.southbound];
    const linePool = pool.filter(
      (a) => allowedLines.has(a.base_route_id) || allowedLines.has(a.route_id)
    );
    const onSchedule = linePool.filter((a) => a.minutes_away >= minBoardMin);
    if (onSchedule.length > 0) {
      return { liveCatchable: onSchedule, showingLivePreviewOnly: false };
    }
    const fallbackNow = linePool.filter((a) => a.minutes_away >= Math.max(0, walkMin - 1));
    return {
      liveCatchable: fallbackNow.length > 0 ? fallbackNow : route.trains,
      showingLivePreviewOnly: leaveOffsetMin > 10,
    };
  }, [liveBoard, firstSeg, allowedLines, route.origin_station.walk_time_min, route.trains, leaveOffsetMin]);

  const activeTrain = liveCatchable[missedCount] ?? liveCatchable[0];
  const backupTrain = liveCatchable[missedCount + 1];

  // Live door-departure countdown target
  const walkSec = route.origin_station.walk_time_min * 60;
  const targetLeaveEpoch = useMemo(() => {
    if (missedCount > 0 && activeTrain && !activeTrain.estimated && activeTrain.arrival_timestamp > 0) {
      return activeTrain.arrival_timestamp - walkSec - 120;
    }
    if (route.leave_by.leave_by_epoch) {
      return route.leave_by.leave_by_epoch;
    }
    if (activeTrain && !activeTrain.estimated && activeTrain.arrival_timestamp > 0) {
      return activeTrain.arrival_timestamp - walkSec - 120;
    }
    return Math.floor(nowMs / 1000);
  }, [missedCount, activeTrain, walkSec, route.leave_by.leave_by_epoch, nowMs]);

  const remainingSec = Math.max(0, Math.round(targetLeaveEpoch - nowMs / 1000));
  const leaveNowUrgent = remainingSec <= 90;

  // Find best distinct backup corridor for 1-tap escape hatch
  const escapeCandidate = useMemo(() => {
    const primaryLine = route.segments[0]?.line;
    let bestIdx = -1;
    let bestScore = -1;
    alternatives.forEach((alt, idx) => {
      if (alt.id === route.id) return;
      const altLine = alt.segments[0]?.line;
      const bonus = altLine !== primaryLine ? 15 : 0;
      const score = alt.reliability_score + bonus;
      if (score > bestScore) {
        bestScore = score;
        bestIdx = idx;
      }
    });
    return bestIdx >= 0 ? { route: alternatives[bestIdx], idx: bestIdx } : null;
  }, [alternatives, route.id, route.segments]);

  const hasDisruption = route.delays.some((d) => d.category === 'SUSPENDED' || d.category === 'DELAYS');

  return (
    <div className="flex flex-col gap-3">
      {/* Top Active Tracking Bar */}
      <div className="flex items-center justify-between gap-2 pb-2" style={{ borderBottom: '1px solid var(--line)' }}>
        <div className="inline-flex items-center gap-2 text-[12px] font-bold">
          <span
            className="w-2 h-2 rounded-full animate-pulse"
            style={{ background: hasDisruption ? 'var(--crimson)' : 'var(--emerald)' }}
          />
          <span>Live Departure</span>
          {liveBoard && (
            <span className="font-mono-num text-[10.5px] font-medium text-[var(--ink-muted)]">
              · {liveBoard.updated_at}
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={onStop}
          className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11.5px] font-semibold hover:bg-[var(--surface-hover)] cursor-pointer transition-colors"
          style={{ color: 'var(--ink-secondary)' }}
        >
          <X className="w-3.5 h-3.5" />
          <span>{t(locale, 'endTrip')}</span>
        </button>
      </div>

      {/* Hero Countdown Card */}
      <div
        className="rounded-2xl p-4 space-y-3"
        style={{
          background: leaveNowUrgent ? 'var(--emerald-soft)' : 'var(--surface-muted)',
          border: leaveNowUrgent ? '1.5px solid var(--emerald)' : '1px solid var(--line)',
        }}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <div
              className="text-[11px] font-bold uppercase tracking-wider"
              style={{ color: leaveNowUrgent ? 'var(--emerald)' : 'var(--ink-muted)' }}
            >
              {leaveNowUrgent ? t(locale, 'walkOutNow') : t(locale, 'walkOutIn')}
            </div>
            <div
              className="font-mono-num text-[34px] font-bold leading-none tracking-tight mt-1"
              style={{ color: leaveNowUrgent ? 'var(--emerald)' : 'var(--ink)' }}
            >
              {leaveNowUrgent ? t(locale, 'now') : formatCountdown(remainingSec)}
            </div>
          </div>

          <div className="text-right">
            <div className="text-[10.5px] font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
              {route.leave_by.target_arrival_time ? t(locale, 'deadline') : t(locale, 'arrives')}
            </div>
            <div className="font-mono-num text-[16px] font-bold mt-0.5">
              {route.leave_by.target_arrival_time ?? route.leave_by.estimated_arrival_time}
            </div>
            <div className="text-[11px] text-[var(--ink-secondary)] mt-0.5">
              {route.origin_station.walk_time_min}m {t(locale, 'walk')} → {route.origin_station.name}
            </div>
          </div>
        </div>

        <ArrivalEnvelopeBar route={route} locale={locale} />
      </div>

      {/* Live Target vs Backup Train Watch */}
      <div
        className="rounded-xl p-3 space-y-2.5"
        style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
      >
        <div className="flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-[var(--ink-muted)]">
            <Radio className="w-3.5 h-3.5 text-[var(--emerald)]" />
            <span>
              {missedCount > 0
                ? t(locale, 'usingBackup')
                : showingLivePreviewOnly
                  ? 'Current Live Service'
                  : t(locale, 'targetTrain')}
            </span>
          </span>
          {missedCount > 0 && (
            <button
              type="button"
              onClick={() => setMissedCount(0)}
              className="inline-flex items-center gap-1 text-[11px] font-semibold text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
            >
              <RotateCcw className="w-3 h-3" />
              <span>{t(locale, 'resetTrain')}</span>
            </button>
          )}
        </div>

        {activeTrain ? (
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2.5 min-w-0">
              <SubwayBullet line={activeTrain.route_id} size="md" />
              <div className="min-w-0">
                <button
                  type="button"
                  onClick={() => openStation(route.origin_station.id)}
                  className="text-[13px] font-bold truncate hover:underline cursor-pointer block text-left"
                >
                  {route.origin_station.name}
                </button>
                <div className="text-[11px] truncate" style={{ color: 'var(--ink-secondary)' }}>
                  {activeTrain.destination} · {route.origin_station.entrance_description}
                </div>
              </div>
            </div>
            <div className="text-right shrink-0">
              <div className="font-mono-num text-[17px] font-bold" style={{ color: 'var(--emerald)' }}>
                {activeTrain.minutes_away === 0 ? t(locale, 'now') : `${activeTrain.minutes_away}m`}
              </div>
              <div className="font-mono-num text-[10.5px] text-[var(--ink-muted)]">
                {activeTrain.arrival_time}
              </div>
            </div>
          </div>
        ) : (
          <div className="text-[12px] text-[var(--ink-muted)]">{t(locale, 'noTrainsSoon')}</div>
        )}

        {/* Backup Train Row + 1-Tap "I missed this train" */}
        {backupTrain && (
          <div
            className="pt-2 flex items-center justify-between gap-2"
            style={{ borderTop: '1px solid var(--line)' }}
          >
            <div className="flex items-center gap-2 text-[11.5px] min-w-0">
              <span className="text-[var(--ink-muted)]">{t(locale, 'backupTrain')}:</span>
              <SubwayBullet line={backupTrain.route_id} size="xs" />
              <strong className="font-mono-num">{backupTrain.minutes_away}m</strong>
              <span className="font-mono-num text-[var(--ink-muted)]">({backupTrain.arrival_time})</span>
            </div>

            <button
              type="button"
              onClick={() => setMissedCount((c) => Math.min(c + 1, Math.max(0, liveCatchable.length - 1)))}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-semibold cursor-pointer hover:bg-[var(--surface-hover)] shrink-0"
              style={{ background: 'var(--surface-solid)', border: '1px solid var(--line)', color: 'var(--ink)' }}
            >
              <SkipForward className="w-3 h-3" />
              <span>{t(locale, 'missedIt')}</span>
            </button>
          </div>
        )}
      </div>

      {/* Active Disruption Alert / Escape Hatch Backup Corridor */}
      {escapeCandidate && (
        <div
          className="rounded-xl p-3 flex items-center justify-between gap-2.5"
          style={{
            background: hasDisruption ? 'var(--amber-soft)' : 'var(--surface-muted)',
            border: hasDisruption ? '1px solid var(--amber)' : '1px solid var(--line)',
          }}
        >
          <div className="min-w-0">
            <div
              className="inline-flex items-center gap-1 text-[11px] font-bold"
              style={{ color: hasDisruption ? 'var(--amber)' : 'var(--ink-secondary)' }}
            >
              {hasDisruption ? <AlertTriangle className="w-3.5 h-3.5" /> : <ShieldCheck className="w-3.5 h-3.5 text-[var(--emerald)]" />}
              <span>{t(locale, 'escapeHatch')}</span>
            </div>
            <div className="flex items-center gap-1.5 mt-1">
              {escapeCandidate.route.segments.map((s, idx) => (
                <span key={`${s.line}-${idx}`} className="inline-flex items-center gap-1">
                  {idx > 0 && <ArrowRight className="w-3 h-3 text-[var(--ink-muted)]" />}
                  <SubwayBullet line={s.line} size="xs" />
                </span>
              ))}
              <span className="text-[11.5px] font-mono-num font-semibold ml-1">
                {escapeCandidate.route.time_breakdown.total_min}m · {escapeCandidate.route.reliability_score}
              </span>
            </div>
          </div>

          <button
            type="button"
            onClick={() => onSwitchRoute(escapeCandidate.idx)}
            className="px-2.5 py-1.5 rounded-lg text-[11.5px] font-semibold cursor-pointer shrink-0 hover:opacity-90"
            style={{ background: 'var(--surface-solid)', border: '1px solid var(--line-strong)', color: 'var(--ink)' }}
          >
            {t(locale, 'switchRoute')}
          </button>
        </div>
      )}

      {/* Compact Interactive Trip Checklist */}
      <div className="space-y-1.5">
        <div
          onClick={() => focusMapOnCoords(route.origin_station.walk_geometry)}
          className="rounded-lg px-3 py-2 flex items-center gap-2 text-[12px] cursor-pointer hover:bg-[var(--surface-hover)]"
          style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
        >
          <Footprints className="w-3.5 h-3.5 text-[var(--emerald)] shrink-0" />
          <span className="truncate font-medium">
            {t(locale, 'walkTo')} {route.origin_station.name} ({route.origin_station.walk_time_min}m ·{' '}
            {formatDistance(route.origin_station.walk_distance_m)})
          </span>
        </div>

        {route.segments.map((seg, idx) => (
          <div key={`${seg.line}-${idx}`} className="space-y-1.5">
            {idx > 0 && (
              <div
                className="rounded-lg px-3 py-1.5 flex items-center gap-1.5 text-[11.5px] font-semibold"
                style={{ background: 'var(--amber-soft)', color: 'var(--amber)' }}
              >
                <ArrowRightLeft className="w-3 h-3" />
                <span>
                  {t(locale, 'transferAt')} {seg.from_station} (~{seg.transfer_min || 3}m)
                </span>
              </div>
            )}
            <div
              onMouseEnter={() => setHoveredLegIndex(idx)}
              onMouseLeave={() => setHoveredLegIndex(null)}
              onClick={() => focusMapOnCoords(seg.geometry)}
              className="rounded-lg px-3 py-2 flex items-center justify-between gap-2 cursor-pointer hover:bg-[var(--surface-hover)]"
              style={{
                background: 'var(--surface-muted)',
                border: '1px solid var(--line)',
                borderLeft: `3px solid ${seg.color}`,
              }}
            >
              <div className="flex items-center gap-2 min-w-0">
                <SubwayBullet line={seg.line} size="xs" />
                <span className="text-[12px] font-semibold truncate">
                  {seg.from_station} → {seg.to_station}
                </span>
              </div>
              <span className="font-mono-num text-[11.5px] font-bold shrink-0 text-[var(--ink-secondary)]">
                {seg.duration_min}m
              </span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
