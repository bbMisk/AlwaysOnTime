import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import type { CommuteCreateRequest, CommuteLiveSummary } from '../types/api';

/** Hook for saved recurring commutes with live leave-by preview & optimistic mutations. */
export function useCommutes() {
  const queryClient = useQueryClient();

  const liveQuery = useQuery({
    queryKey: ['commutes-live'],
    queryFn: api.getLiveCommutes,
    staleTime: 30_000,
    refetchInterval: 60_000,
  });

  const saveCommute = useMutation({
    mutationFn: (payload: CommuteCreateRequest) => api.createCommute(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['commutes-live'] });
    },
  });

  const deleteCommute = useMutation({
    mutationFn: (id: number) => api.deleteCommute(id),
    onMutate: async (id: number) => {
      await queryClient.cancelQueries({ queryKey: ['commutes-live'] });
      const prev = queryClient.getQueryData<CommuteLiveSummary[]>(['commutes-live']) ?? [];
      queryClient.setQueryData<CommuteLiveSummary[]>(
        ['commutes-live'],
        prev.filter((item) => item.commute.id !== id)
      );
      return { prev };
    },
    onError: (_err, _id, ctx) => {
      if (ctx?.prev) queryClient.setQueryData(['commutes-live'], ctx.prev);
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ['commutes-live'] });
    },
  });

  return {
    commutes: liveQuery.data ?? [],
    isLoading: liveQuery.isLoading,
    saveCommute,
    deleteCommute,
  };
}
