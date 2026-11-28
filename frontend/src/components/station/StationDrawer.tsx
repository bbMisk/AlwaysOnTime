import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Accessibility,
  AlertTriangle,
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  Bookmark,
  DoorOpen,
  Loader2,
  Navigation,
  RefreshCw,
} from 'lucide-react';
import { api } from '../../api/client';
import { t } from '../../lib/i18n';
import { useAppStore } from '../../store/useAppStore';
import type { Arrival } from '../../types/api';
import { SubwayBullet } from '../common/SubwayBullet';

function DirectionList({
  label,
  icon,
  arrivals,
  emptyLabel,
}: {
  label: string;
  icon: 'up' | 'down';
  arrivals: Arrival[];
  emptyLabel: string;
}) {
  return (
    <div className="rounded-xl overflow-hidden" style={{ border: '1px solid var(--line)', background: 'var(--surface-muted)' }}>
      <div
        className="px-3 py-2 flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider"
        style={{ background: 'var(--surface-hover)', borderBottom: '1px solid var(--line)', color: 'var(--ink-secondary)' }}
      >
        {icon === 'up' ? <ArrowUp className="w-3.5 h-3.5" /> : <ArrowDown className="w-3.5 h-3.5" />}
        <span className="truncate">{label}</span>
      </div>
      {arrivals.length === 0 ? (
        <div className="px-3 py-4 text-[12px] text-[var(--ink-muted)] text-center">{emptyLabel}</div>
      ) : (
        <div>
          {arrivals.slice(0, 6).map((a, idx) => (
            <div
              key={`${a.trip_id}-${a.arrival_timestamp}-${idx}`}
              className="px-3 py-2 flex items-center justify-between gap-2"
              style={{ borderBottom: idx < Math.min(arrivals.length, 6) - 1 ? '1px solid var(--line)' : 'none' }}
            >
              <div className="flex items-center gap-2 min-w-0">
                <SubwayBullet line={a.route_id} size="sm" />
                <span className="text-[12.5px] font-medium truncate" style={{ color: 'var(--ink)' }}>
                  {a.destination}
                </span>
              </div>
              <div className="text-right shrink-0">
                <span className="font-mono-num text-[13.5px] font-bold" style={{ color: a.minutes_away <= 1 ? 'var(--emerald)' : 'var(--ink)' }}>
                  {a.minutes_away === 0 ? 'Now' : `${a.minutes_away} min`}
                </span>
                <span className="ml-1.5 font-mono-num text-[10.5px]" style={{ color: 'var(--ink-muted)' }}>
                  {a.arrival_time}
                </span>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function StationDrawer({ stationId }: { stationId: number }) {
  const queryClient = useQueryClient();
  const { locale, openStation, setActiveTab, setOrigin, setDestination } = useAppStore();

  const { data, isLoading, isFetching, refetch } = useQuery({
    queryKey: ['station-detail', stationId],
    queryFn: () => api.getStationDetail(stationId),
    refetchInterval: 25000,
  });

  const { data: favorites = [] } = useQuery({
    queryKey: ['favorites'],
    queryFn: api.getFavorites,
  });

  const savedEntry = favorites.find((f) => f.station_id === stationId);

  const toggleSaveMutation = useMutation({
    mutationFn: async () => {
      if (savedEntry) {
        await api.removeFavorite(savedEntry.id);
      } else {
        await api.addFavorite({ station_id: stationId });
      }
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['favorites'] });
      void queryClient.invalidateQueries({ queryKey: ['favorites-alerts'] });
    },
  });

  if (isLoading || !data) {
    return (
      <div className="flex items-center justify-center py-12 text-[var(--ink-muted)]">
        <Loader2 className="w-5 h-5 animate-spin" />
      </div>
    );
  }

  const { station, board, siblings, entrances, alerts, elevator_outages } = data;

  return (
    <div className="flex flex-col gap-3.5">
      {/* Header navigation */}
      <div className="flex items-center justify-between gap-2 pb-2" style={{ borderBottom: '1px solid var(--line)' }}>
        <button
          type="button"
          onClick={() => openStation(null)}
          className="inline-flex items-center gap-1.5 text-[12.5px] font-semibold hover:opacity-75 cursor-pointer"
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Back</span>
        </button>

        <button
          type="button"
          onClick={() => void refetch()}
          className="inline-flex items-center gap-1 text-[11px] font-semibold text-[var(--ink-muted)] hover:text-[var(--ink)] cursor-pointer"
        >
          <RefreshCw className={`w-3 h-3 ${isFetching ? 'animate-spin' : ''}`} />
          <span className="font-mono-num">{board.updated_at}</span>
        </button>
      </div>

      {/* Station Identity */}
      <div>
        <div className="flex items-start justify-between gap-2">
          <div>
            <h2 className="text-[18px] font-bold tracking-tight leading-tight">{station.name}</h2>
            <p className="text-[11.5px] mt-0.5" style={{ color: 'var(--ink-muted)' }}>
              {[station.borough, station.branch_line, `GTFS ${station.gtfs_stop_id}`].filter(Boolean).join(' · ')}
            </p>
          </div>
          <button
            type="button"
            onClick={() => toggleSaveMutation.mutate()}
            disabled={toggleSaveMutation.isPending}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-[11.5px] font-semibold cursor-pointer transition-colors shrink-0"
            style={{
              background: savedEntry ? 'var(--accent)' : 'var(--surface-muted)',
              color: savedEntry ? 'var(--accent-fg)' : 'var(--ink)',
              border: '1px solid var(--line)',
            }}
          >
            <Bookmark className="w-3.5 h-3.5" fill={savedEntry ? 'currentColor' : 'none'} />
            <span>{savedEntry ? t(locale, 'savedLabel') : t(locale, 'save')}</span>
          </button>
        </div>

        <div className="flex items-center flex-wrap gap-1.5 mt-2.5">
          {station.lines.map((l) => (
            <SubwayBullet key={l} line={l} size="sm" />
          ))}
          {station.accessible >= 1 && (
            <span
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10.5px] font-semibold"
              style={{ background: 'var(--emerald-soft)', color: 'var(--emerald)' }}
            >
              <Accessibility className="w-3 h-3" />
              <span>{station.accessible === 1 ? 'ADA Accessible' : 'Partial ADA'}</span>
            </span>
          )}
        </div>

        {/* Plan From / Plan To shortcuts */}
        <div className="grid grid-cols-2 gap-2 mt-3">
          <button
            type="button"
            onClick={() => {
              setOrigin({ label: station.name, lat: station.latitude, lon: station.longitude });
              setActiveTab('plan');
            }}
            className="py-1.5 px-3 rounded-lg text-[12px] font-semibold inline-flex items-center justify-center gap-1.5 cursor-pointer hover:bg-[var(--surface-hover)]"
            style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
          >
            <Navigation className="w-3.5 h-3.5 text-[var(--emerald)]" />
            <span>{t(locale, 'fromHere')}</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setDestination({ label: station.name, lat: station.latitude, lon: station.longitude });
              setActiveTab('plan');
            }}
            className="py-1.5 px-3 rounded-lg text-[12px] font-semibold inline-flex items-center justify-center gap-1.5 cursor-pointer hover:bg-[var(--surface-hover)]"
            style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
          >
            <Navigation className="w-3.5 h-3.5 text-[var(--crimson)]" />
            <span>{t(locale, 'toHere')}</span>
          </button>
        </div>
      </div>

      {/* Live Countdown Boards */}
      <div className="space-y-2.5">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
          {t(locale, 'departures')}
        </div>
        <DirectionList
          label={board.north_label}
          icon="up"
          arrivals={board.northbound}
          emptyLabel={t(locale, 'noTrainsSoon')}
        />
        <DirectionList
          label={board.south_label}
          icon="down"
          arrivals={board.southbound}
          emptyLabel={t(locale, 'noTrainsSoon')}
        />
      </div>

      {/* Elevator Outages & Station Alerts */}
      {(elevator_outages.length > 0 || alerts.length > 0) && (
        <div className="space-y-2">
          {elevator_outages.map((o) => (
            <div
              key={o.equipment}
              className="rounded-lg p-2.5 text-[11.5px]"
              style={{ background: 'var(--crimson-soft)', color: 'var(--crimson)' }}
            >
              <div className="font-semibold flex items-center gap-1.5">
                <Accessibility className="w-3.5 h-3.5" />
                <span>
                  {o.equipment_type} {o.equipment} out of service
                </span>
              </div>
              <div className="mt-0.5 text-[var(--ink)]">{o.serving}</div>
            </div>
          ))}
          {alerts.slice(0, 3).map((a) => (
            <div
              key={a.id}
              className="rounded-lg p-2.5 text-[11.5px]"
              style={{ background: 'var(--amber-soft)', border: '1px solid var(--line)' }}
            >
              <div className="flex items-center gap-1 font-semibold mb-0.5 text-[var(--amber)]">
                <AlertTriangle className="w-3.5 h-3.5" />
                <span>{a.alert_type}</span>
              </div>
              <p style={{ color: 'var(--ink)' }}>{a.header}</p>
            </div>
          ))}
        </div>
      )}

      {/* Complex Transfer Platforms */}
      {siblings.length > 0 && (
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-muted)] mb-1.5">
            {t(locale, 'complexTransfers')}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {siblings.map((sib) => (
              <button
                key={sib.id}
                type="button"
                onClick={() => openStation(sib.id)}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11.5px] font-medium cursor-pointer hover:bg-[var(--surface-hover)]"
                style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
              >
                <span>{sib.name}</span>
                {sib.lines.map((l) => (
                  <SubwayBullet key={l} line={l} size="xs" />
                ))}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Official Entrances */}
      {entrances.length > 0 && (
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-muted)] mb-1.5 flex items-center gap-1.5">
            <DoorOpen className="w-3.5 h-3.5" />
            <span>
              {t(locale, 'entrances')} ({entrances.length})
            </span>
          </div>
          <div className="grid grid-cols-2 gap-1.5">
            {entrances.slice(0, 8).map((ent) => (
              <div
                key={ent.id}
                className="px-2.5 py-1.5 rounded-lg text-[11px] flex items-center gap-1.5"
                style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
              >
                {ent.accessible && <Accessibility className="w-3 h-3 shrink-0 text-[var(--emerald)]" />}
                <span className="truncate font-medium">{ent.description}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
