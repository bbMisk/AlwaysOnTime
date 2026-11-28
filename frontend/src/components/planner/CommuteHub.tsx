import { useQuery } from '@tanstack/react-query';
import { ArrowRight, Bookmark, Clock, Loader2, MapPin, Trash2 } from 'lucide-react';
import { api } from '../../api/client';
import { useCommutes } from '../../hooks/useCommutes';
import { t } from '../../lib/i18n';
import { PRESET_TRIPS } from '../../lib/mta';
import { useAppStore } from '../../store/useAppStore';
import { SubwayBullet } from '../common/SubwayBullet';

function format24To12(hhmm: string): string {
  const [hStr, mStr] = hhmm.split(':');
  const h = Number(hStr);
  if (Number.isNaN(h)) return hhmm;
  const suffix = h >= 12 ? 'PM' : 'AM';
  const h12 = h % 12 || 12;
  return `${h12}:${mStr ?? '00'} ${suffix}`;
}

export function CommuteHub() {
  const { locale, openStation, requestPlan } = useAppStore();
  const { commutes, isLoading, deleteCommute } = useCommutes();

  const { data: favorites = [] } = useQuery({
    queryKey: ['favorites'],
    queryFn: api.getFavorites,
  });

  const pinnedStations = favorites.filter((f) => f.station_id !== null && f.station_name);

  return (
    <div className="space-y-4 pt-1">
      {/* Saved Recurring Commutes with Live Leave-By Previews */}
      {(commutes.length > 0 || isLoading) && (
        <section className="space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-muted)] inline-flex items-center gap-1.5">
              <Bookmark className="w-3 h-3" />
              <span>{t(locale, 'yourCommutes')}</span>
            </span>
            {isLoading && <Loader2 className="w-3 h-3 animate-spin text-[var(--ink-muted)]" />}
          </div>

          <div className="space-y-2">
            {commutes.map((item) => {
              const { commute } = item;
              const toneColor =
                item.status_tone === 'clear'
                  ? 'var(--emerald)'
                  : item.status_tone === 'delayed'
                    ? 'var(--crimson)'
                    : 'var(--amber)';

              return (
                <div
                  key={commute.id}
                  onClick={() =>
                    requestPlan({
                      origin: { label: commute.origin_label, lat: commute.origin_lat, lon: commute.origin_lon },
                      destination: { label: commute.dest_label, lat: commute.dest_lat, lon: commute.dest_lon },
                      mode: commute.mode,
                      arriveBy: commute.arrive_by,
                      bufferProfile: commute.buffer_profile,
                      accessibleOnly: commute.accessible_only,
                    })
                  }
                  className="group rounded-xl p-3 cursor-pointer transition-colors hover:bg-[var(--surface-hover)]"
                  style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span className="text-[13px] font-bold truncate" style={{ color: 'var(--ink)' }}>
                          {commute.name}
                        </span>
                        {commute.mode === 'arrive_by' && (
                          <span
                            className="inline-flex items-center gap-0.5 text-[10.5px] font-mono-num font-semibold px-1.5 py-0.5 rounded"
                            style={{ background: 'var(--surface-solid)', color: 'var(--ink-secondary)' }}
                          >
                            <Clock className="w-2.5 h-2.5" />
                            {format24To12(commute.arrive_by)}
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] truncate mt-0.5" style={{ color: 'var(--ink-muted)' }}>
                        {commute.origin_label} → {commute.dest_label}
                      </div>
                    </div>

                    <div className="flex items-start gap-1.5 shrink-0">
                      <div className="text-right">
                        <div className="text-[10px] font-bold uppercase tracking-wider text-[var(--ink-muted)]">
                          {t(locale, 'leave')}
                        </div>
                        <div className="font-mono-num text-[14.5px] font-bold leading-tight">
                          {item.leave_by_time === 'Now' ? t(locale, 'now') : item.leave_by_time}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          deleteCommute.mutate(commute.id);
                        }}
                        aria-label={`Delete ${commute.name}`}
                        className="p-1 rounded opacity-55 group-hover:opacity-100 hover:bg-[var(--surface-solid)] hover:text-[var(--crimson)] cursor-pointer transition-opacity"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>

                  <div className="flex items-center justify-between gap-2 mt-2 pt-2" style={{ borderTop: '1px solid var(--line)' }}>
                    <div className="flex items-center gap-1">
                      {item.lines.slice(0, 4).map((l) => (
                        <SubwayBullet key={l} line={l} size="xs" />
                      ))}
                      {item.total_min && (
                        <span className="ml-1 text-[11px] font-mono-num text-[var(--ink-muted)]">
                          {item.total_min}m
                        </span>
                      )}
                    </div>
                    <span className="inline-flex items-center gap-1 text-[11px] font-semibold truncate" style={{ color: toneColor }}>
                      <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ background: toneColor }} />
                      <span className="truncate">{item.headline}</span>
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Pinned Stations Quick Strip */}
      {pinnedStations.length > 0 && (
        <section className="space-y-1.5">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
            {t(locale, 'pinnedStations')}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {pinnedStations.map((fav) => (
              <button
                key={fav.id}
                type="button"
                onClick={() => fav.station_id && openStation(fav.station_id)}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-[11.5px] font-semibold cursor-pointer hover:bg-[var(--surface-hover)] transition-colors"
                style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
              >
                <MapPin className="w-3 h-3 text-[var(--ink-muted)]" />
                <span className="truncate max-w-[135px]">{fav.station_name}</span>
                {fav.lines.slice(0, 2).map((l) => (
                  <SubwayBullet key={l} line={l} size="xs" />
                ))}
              </button>
            ))}
          </div>
        </section>
      )}

      {/* Starter NYC Trips */}
      <section className="space-y-1.5">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
          {t(locale, 'starterTrips')}
        </div>
        <div className="grid grid-cols-1 gap-1.5">
          {PRESET_TRIPS.map((trip) => (
            <button
              key={trip.label}
              type="button"
              onClick={() =>
                requestPlan({
                  origin: trip.origin,
                  destination: trip.destination,
                })
              }
              className="w-full text-left px-3 py-2 rounded-lg text-[12.5px] font-medium transition-colors hover:bg-[var(--surface-hover)] cursor-pointer flex items-center justify-between gap-2"
              style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
            >
              <span className="truncate">{trip.label}</span>
              <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-[var(--ink-muted)] shrink-0">
                <span>{t(locale, 'run')}</span>
                <ArrowRight className="w-3 h-3" />
              </span>
            </button>
          ))}
        </div>
      </section>

      <p className="text-[11.5px] leading-relaxed" style={{ color: 'var(--ink-muted)' }}>
        {t(locale, 'clickMapHint')}
      </p>
    </div>
  );
}
