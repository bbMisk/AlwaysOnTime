import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Accessibility, AlertTriangle, CheckCircle2, Navigation, Trash2 } from 'lucide-react';
import { api } from '../../api/client';
import { t } from '../../lib/i18n';
import { ALL_SUBWAY_LINES } from '../../lib/mta';
import { useAppStore } from '../../store/useAppStore';
import { SubwayBullet } from '../common/SubwayBullet';

export function FavoritesPanel() {
  const queryClient = useQueryClient();
  const { locale, openStation, setOrigin, setActiveTab } = useAppStore();

  const { data: favorites = [] } = useQuery({
    queryKey: ['favorites'],
    queryFn: api.getFavorites,
  });

  const { data: favAlerts } = useQuery({
    queryKey: ['favorites-alerts'],
    queryFn: api.getFavoriteAlerts,
    refetchInterval: 45000,
  });

  const watchedLineMap = new Map<string, number>();
  const savedStations = favorites.filter((f) => {
    if (f.route_id && f.station_id === null) {
      watchedLineMap.set(f.route_id, f.id);
      return false;
    }
    return f.station_id !== null;
  });

  const toggleLineMutation = useMutation({
    mutationFn: async (line: string) => {
      const existingId = watchedLineMap.get(line);
      if (existingId !== undefined) {
        await api.removeFavorite(existingId);
      } else {
        await api.addFavorite({ route_id: line });
      }
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['favorites'] });
      void queryClient.invalidateQueries({ queryKey: ['favorites-alerts'] });
    },
  });

  const deleteFavMutation = useMutation({
    mutationFn: (id: number) => api.removeFavorite(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['favorites'] });
      void queryClient.invalidateQueries({ queryKey: ['favorites-alerts'] });
    },
  });

  return (
    <div className="flex flex-col gap-4">
      {/* Watched Lines Selector */}
      <div>
        <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-muted)] mb-2">
          {t(locale, 'watchedLines')}
        </div>
        <div className="flex flex-wrap gap-1.5">
          {ALL_SUBWAY_LINES.map((line) => {
            const watched = watchedLineMap.has(line);
            return (
              <button
                key={line}
                type="button"
                aria-pressed={watched}
                onClick={() => toggleLineMutation.mutate(line)}
                className="p-0.5 rounded-full transition-all cursor-pointer hover:scale-105"
                style={{
                  opacity: watched ? 1 : 0.35,
                  outline: watched ? '2px solid var(--ink)' : 'none',
                }}
              >
                <SubwayBullet line={line} size="sm" />
              </button>
            );
          })}
        </div>
      </div>

      {/* Personalized Commute Alerts */}
      <div>
        <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-muted)] mb-2">
          {t(locale, 'personalizedAlerts')}
        </div>
        {!favAlerts || !favAlerts.has_favorites ? (
          <div
            className="rounded-xl p-3 text-[12px] text-[var(--ink-muted)]"
            style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
          >
            Toggle lines above or pin stations on the map to monitor personalized commute alerts.
          </div>
        ) : favAlerts.alerts.length === 0 && favAlerts.elevator_outages.length === 0 ? (
          <div
            className="rounded-xl p-3 text-[12px] flex items-center gap-2"
            style={{ background: 'var(--emerald-soft)', color: 'var(--emerald)' }}
          >
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span className="font-medium">All clear on your watched lines &amp; stations.</span>
          </div>
        ) : (
          <div className="space-y-2">
            {favAlerts.elevator_outages.map((o) => (
              <div
                key={o.equipment}
                className="rounded-xl p-2.5 text-[11.5px]"
                style={{ background: 'var(--crimson-soft)', border: '1px solid var(--line)' }}
              >
                <div className="flex items-center gap-1.5 font-semibold text-[var(--crimson)]">
                  <Accessibility className="w-3.5 h-3.5" />
                  <span>{o.matched_station}</span>
                </div>
                <p className="mt-0.5">{o.serving}</p>
              </div>
            ))}
            {favAlerts.alerts.slice(0, 6).map((a) => (
              <div
                key={a.id}
                className="rounded-xl p-2.5 text-[11.5px]"
                style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
              >
                <div className="flex items-center gap-1 mb-1">
                  {a.lines.slice(0, 5).map((l) => (
                    <SubwayBullet key={l} line={l} size="xs" />
                  ))}
                  <span className="ml-auto inline-flex items-center gap-1 text-[10.5px] font-semibold text-[var(--amber)]">
                    <AlertTriangle className="w-3 h-3" />
                    {a.alert_type}
                  </span>
                </div>
                <p style={{ color: 'var(--ink)' }}>{a.header}</p>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Saved Stations */}
      <div>
        <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-muted)] mb-2">
          {t(locale, 'savedStations')} ({savedStations.length})
        </div>
        {savedStations.length === 0 ? (
          <p className="text-[12px] text-[var(--ink-muted)]">{t(locale, 'noSavedYet')}</p>
        ) : (
          <div className="space-y-2">
            {savedStations.map((fav) => (
              <div
                key={fav.id}
                className="rounded-xl p-3 flex flex-col gap-2"
                style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
              >
                <div className="flex items-start justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => fav.station_id && openStation(fav.station_id)}
                    className="text-left hover:underline cursor-pointer"
                  >
                    <div className="text-[13px] font-semibold">{fav.station_name}</div>
                    {fav.borough && (
                      <div className="text-[11px] text-[var(--ink-muted)]">{fav.borough}</div>
                    )}
                  </button>
                  <button
                    type="button"
                    onClick={() => deleteFavMutation.mutate(fav.id)}
                    className="p-1 rounded hover:bg-[var(--surface-hover)] text-[var(--ink-muted)] hover:text-[var(--crimson)] cursor-pointer"
                    aria-label="Remove saved station"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>

                <div className="flex items-center justify-between gap-2">
                  <div className="flex flex-wrap gap-1">
                    {fav.lines.map((l) => (
                      <SubwayBullet key={l} line={l} size="xs" />
                    ))}
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      if (fav.station_name && fav.latitude !== null && fav.longitude !== null) {
                        setOrigin({ label: fav.station_name, lat: fav.latitude, lon: fav.longitude });
                        setActiveTab('plan');
                      }
                    }}
                    className="inline-flex items-center gap-1 text-[11px] font-semibold hover:opacity-75 cursor-pointer"
                  >
                    <Navigation className="w-3 h-3 text-[var(--emerald)]" />
                    <span>{t(locale, 'fromHere')}</span>
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
