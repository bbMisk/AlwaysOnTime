import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import type { FavoriteItem, Station } from '../types/api';

/** Shared optimistic favorites mutations for StationDrawer & FavoritesPanel. */
export function useFavoriteActions() {
  const queryClient = useQueryClient();

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ['favorites'] });
    void queryClient.invalidateQueries({ queryKey: ['favorites-alerts'] });
  };

  const applyOptimistic = async (updater: (prev: FavoriteItem[]) => FavoriteItem[]) => {
    await queryClient.cancelQueries({ queryKey: ['favorites'] });
    const prev = queryClient.getQueryData<FavoriteItem[]>(['favorites']) ?? [];
    queryClient.setQueryData<FavoriteItem[]>(['favorites'], updater(prev));
    return { prev };
  };

  const toggleStation = useMutation({
    mutationFn: async ({ station, existingId }: { station: Station; existingId?: number }) => {
      if (existingId !== undefined && existingId > 0) {
        await api.removeFavorite(existingId);
      } else if (existingId === undefined) {
        await api.addFavorite({ station_id: station.id });
      }
    },
    onMutate: ({ station, existingId }) =>
      applyOptimistic((prev) =>
        existingId !== undefined
          ? prev.filter((f) => f.id !== existingId)
          : [
              {
                id: -Date.now(),
                station_id: station.id,
                gtfs_stop_id: station.gtfs_stop_id,
                route_id: null,
                station_name: station.name,
                borough: station.borough,
                accessible: station.accessible >= 1,
                lines: station.lines,
                latitude: station.latitude,
                longitude: station.longitude,
              },
              ...prev,
            ]
      ),
    onError: (_err, _vars, ctx) => {
      if (ctx?.prev) queryClient.setQueryData(['favorites'], ctx.prev);
    },
    onSettled: invalidate,
  });

  const toggleLine = useMutation({
    mutationFn: async ({ line, existingId }: { line: string; existingId?: number }) => {
      if (existingId !== undefined && existingId > 0) {
        await api.removeFavorite(existingId);
      } else if (existingId === undefined) {
        await api.addFavorite({ route_id: line });
      }
    },
    onMutate: ({ line, existingId }) =>
      applyOptimistic((prev) =>
        existingId !== undefined
          ? prev.filter((f) => f.id !== existingId)
          : [
              {
                id: -Date.now(),
                station_id: null,
                gtfs_stop_id: null,
                route_id: line,
                station_name: null,
                borough: '',
                accessible: false,
                lines: [line],
                latitude: null,
                longitude: null,
              },
              ...prev,
            ]
      ),
    onError: (_err, _vars, ctx) => {
      if (ctx?.prev) queryClient.setQueryData(['favorites'], ctx.prev);
    },
    onSettled: invalidate,
  });

  const removeFavorite = useMutation({
    mutationFn: (id: number) => api.removeFavorite(id),
    onMutate: (id) => applyOptimistic((prev) => prev.filter((f) => f.id !== id)),
    onError: (_err, _vars, ctx) => {
      if (ctx?.prev) queryClient.setQueryData(['favorites'], ctx.prev);
    },
    onSettled: invalidate,
  });

  return { toggleStation, toggleLine, removeFavorite };
}
