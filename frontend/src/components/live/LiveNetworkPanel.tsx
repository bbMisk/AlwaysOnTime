import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Accessibility, AlertTriangle, CheckCircle2, Loader2, X } from 'lucide-react';
import { api } from '../../api/client';
import { t } from '../../lib/i18n';
import { getLineDisplayName, MTA_TRUNK_GROUPS } from '../../lib/mta';
import { useAppStore } from '../../store/useAppStore';
import { SubwayBullet } from '../common/SubwayBullet';

export function LiveNetworkPanel() {
  const { locale, activeLineFilter, toggleLineFilter } = useAppStore();
  const [subTab, setSubTab] = useState<'alerts' | 'elevators'>('alerts');

  const { data: status, isLoading: loadingStatus } = useQuery({
    queryKey: ['network-status'],
    queryFn: api.getNetworkStatus,
    refetchInterval: 45000,
  });

  const { data: alerts = [], isLoading: loadingAlerts } = useQuery({
    queryKey: ['network-alerts', activeLineFilter],
    queryFn: () => api.getAlerts(activeLineFilter),
    refetchInterval: 60000,
  });

  const { data: acc } = useQuery({
    queryKey: ['network-accessibility'],
    queryFn: api.getAccessibility,
    refetchInterval: 120000,
  });

  const lineStatusMap = new Map((status?.lines ?? []).map((l) => [l.line, l]));

  const filteredOutages = useMemo(() => {
    const all = acc?.outages ?? [];
    if (!activeLineFilter) return all;
    const target = activeLineFilter.toUpperCase();
    return all.filter((out) =>
      out.lines.some((line) => {
        const norm = line.trim().toUpperCase();
        if (norm === target) return true;
        if ((target === 'GS' || target === 'FS' || target === 'H') && norm === 'S') return true;
        return false;
      })
    );
  }, [acc?.outages, activeLineFilter]);

  return (
    <div className="flex flex-col gap-3.5">
      {/* Compact Network Health Strip */}
      {loadingStatus ? (
        <div className="flex items-center justify-center py-6 text-[var(--ink-muted)]">
          <Loader2 className="w-4 h-4 animate-spin" />
        </div>
      ) : (
        status && (
          <div className="grid grid-cols-4 gap-1.5">
            {[
              { label: t(locale, 'good'), val: status.counts.good_service, color: 'var(--emerald)' },
              { label: t(locale, 'delays'), val: status.counts.delays, color: 'var(--amber)' },
              {
                label: t(locale, 'change'),
                val: status.counts.service_change + status.counts.planned_work,
                color: 'var(--ink-secondary)',
              },
              { label: t(locale, 'susp'), val: status.counts.suspended, color: 'var(--crimson)' },
            ].map((cell) => (
              <div
                key={cell.label}
                className="rounded-lg p-2 text-center"
                style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
              >
                <div className="font-mono-num text-[17px] font-bold leading-none" style={{ color: cell.color }}>
                  {cell.val}
                </div>
                <div className="text-[10px] font-semibold uppercase tracking-wider mt-1 text-[var(--ink-muted)]">
                  {cell.label}
                </div>
              </div>
            ))}
          </div>
        )
      )}

      {/* Official MTA Trunk-Grouped Line Matrix */}
      <div>
        <div className="flex items-center justify-between mb-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
            {t(locale, 'networkStatus')}
          </span>
          {activeLineFilter && (
            <button
              type="button"
              onClick={() => toggleLineFilter(null)}
              className="inline-flex items-center gap-1 text-[11px] font-semibold hover:opacity-75 cursor-pointer"
              style={{ color: 'var(--ink)' }}
            >
              <span>Filter: {getLineDisplayName(activeLineFilter)}</span>
              <X className="w-3 h-3" />
            </button>
          )}
        </div>

        <div className="flex flex-wrap gap-1.5">
          {MTA_TRUNK_GROUPS.flat().map((line) => {
            const st = lineStatusMap.get(line);
            const isSelected = activeLineFilter === line;
            const displayName = getLineDisplayName(line);
            const dotColor =
              st?.severity === 'error'
                ? 'var(--crimson)'
                : st?.severity === 'warning'
                  ? 'var(--amber)'
                  : st?.severity === 'info'
                    ? '#38bdf8'
                    : 'var(--emerald)';

            return (
              <button
                key={line}
                type="button"
                onClick={() => toggleLineFilter(line)}
                aria-label={`${displayName} — ${st?.status ?? 'Good Service'}`}
                aria-pressed={isSelected}
                title={`${displayName}: ${st?.status ?? 'GOOD SERVICE'}`}
                className="relative p-1 rounded-full transition-opacity hover:opacity-90 cursor-pointer"
                style={{
                  outline: isSelected ? '2px solid var(--ink)' : 'none',
                  opacity: activeLineFilter && !isSelected ? 0.35 : 1,
                }}
              >
                <SubwayBullet line={line} size="sm" decorative />
                <span
                  aria-hidden="true"
                  className="absolute -bottom-0.5 -right-0.5 w-2.5 h-2.5 rounded-full border-2 pointer-events-none"
                  style={{ background: dotColor, borderColor: 'var(--surface-solid)' }}
                />
              </button>
            );
          })}
        </div>
      </div>

      {/* Sub-tabs: Alerts vs Elevators */}
      <div
        className="grid grid-cols-2 p-0.5 rounded-lg text-[12px] font-semibold"
        style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
      >
        <button
          type="button"
          onClick={() => setSubTab('alerts')}
          className="py-1.5 rounded-md cursor-pointer transition-colors"
          style={{
            background: subTab === 'alerts' ? 'var(--surface-solid)' : 'transparent',
            color: subTab === 'alerts' ? 'var(--ink)' : 'var(--ink-muted)',
          }}
        >
          {t(locale, 'alerts')} ({alerts.length})
        </button>
        <button
          type="button"
          onClick={() => setSubTab('elevators')}
          className="py-1.5 rounded-md cursor-pointer transition-colors"
          style={{
            background: subTab === 'elevators' ? 'var(--surface-solid)' : 'transparent',
            color: subTab === 'elevators' ? 'var(--ink)' : 'var(--ink-muted)',
          }}
        >
          {t(locale, 'elevators')} ({activeLineFilter ? filteredOutages.length : acc?.active_elevator_outages ?? 0})
        </button>
      </div>

      {/* Feed Content */}
      {subTab === 'alerts' ? (
        loadingAlerts ? (
          <div className="flex justify-center py-6 text-[var(--ink-muted)]">
            <Loader2 className="w-4 h-4 animate-spin" />
          </div>
        ) : alerts.length === 0 ? (
          <div className="py-8 text-center text-[12px] text-[var(--ink-muted)] flex flex-col items-center gap-1.5">
            <CheckCircle2 className="w-5 h-5 text-[var(--emerald)]" />
            <span>{t(locale, 'noAlerts')}</span>
          </div>
        ) : (
          <div className="space-y-2">
            {alerts.map((alert) => (
              <article
                key={alert.id}
                className="rounded-xl p-3 text-[12px]"
                style={{
                  background: 'var(--surface-muted)',
                  border: '1px solid var(--line)',
                  borderLeft: `3px solid ${
                    alert.severity === 'error'
                      ? 'var(--crimson)'
                      : alert.severity === 'warning'
                        ? 'var(--amber)'
                        : '#0284c7'
                  }`,
                }}
              >
                <div className="flex items-center flex-wrap gap-1 mb-1.5">
                  {alert.lines.slice(0, 6).map((l) => (
                    <SubwayBullet key={l} line={l} size="xs" />
                  ))}
                  <span
                    className="ml-auto text-[10.5px] font-semibold uppercase tracking-wide"
                    style={{
                      color:
                        alert.severity === 'error'
                          ? 'var(--crimson)'
                          : alert.severity === 'warning'
                            ? 'var(--amber)'
                            : 'var(--ink-muted)',
                    }}
                  >
                    {alert.alert_type}
                  </span>
                </div>
                <p className="font-medium leading-snug" style={{ color: 'var(--ink)' }}>
                  {alert.header}
                </p>
              </article>
            ))}
          </div>
        )
      ) : (
        <div className="space-y-2.5">
          {acc && (
            <div
              className="rounded-lg px-3 py-2 flex items-center justify-between text-[11.5px]"
              style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
            >
              <span className="inline-flex items-center gap-1.5 font-semibold">
                <Accessibility className="w-3.5 h-3.5 text-[var(--emerald)]" />
                <span>
                  {acc.accessible_stations} / {acc.total_stations} {t(locale, 'adaStations')}
                </span>
              </span>
              <span className="text-[var(--ink-muted)] font-mono-num">
                {acc.active_elevator_outages} elev · {acc.active_escalator_outages} esc
              </span>
            </div>
          )}

          {filteredOutages.length === 0 ? (
            <div className="py-8 text-center text-[12px] text-[var(--ink-muted)] flex flex-col items-center gap-1.5">
              <CheckCircle2 className="w-5 h-5 text-[var(--emerald)]" />
              <span>{t(locale, 'noElevatorOutages')}</span>
            </div>
          ) : (
            filteredOutages.map((out) => (
              <div
                key={`${out.station}-${out.equipment}`}
                className="rounded-xl p-3 text-[12px]"
                style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
              >
                <div className="flex items-center gap-1.5 mb-1">
                  <AlertTriangle className="w-3.5 h-3.5 shrink-0 text-[var(--crimson)]" />
                  <strong className="truncate">{out.station}</strong>
                  <div className="flex items-center gap-1 ml-auto shrink-0">
                    {out.lines.slice(0, 4).map((l) => (
                      <SubwayBullet key={l} line={l} size="xs" />
                    ))}
                  </div>
                </div>
                <p className="text-[11.5px]" style={{ color: 'var(--ink-secondary)' }}>
                  {out.serving}
                </p>
                <div className="text-[10.5px] mt-1 font-mono-num" style={{ color: 'var(--ink-muted)' }}>
                  {out.equipment} · {out.reason} · Est. {out.estimated_return}
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
