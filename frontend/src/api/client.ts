/** Typed HTTP client for AlwaysOnTime FastAPI v1 endpoints. */

import type {
  AccessibilitySummary,
  CommuteCreateRequest,
  CommuteLiveSummary,
  FavoriteItem,
  FavoritesAlertsResponse,
  LiveTrain,
  LocationSuggestion,
  NetworkStatusSummary,
  RoutePlanRequest,
  RoutePlanResponse,
  SavedCommute,
  ServiceAlert,
  Station,
  StationBoard,
  StationDetailResponse,
  TrackShapesGeoJSON,
} from '../types/api';

class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`;
    try {
      const body = (await resp.json()) as { detail?: string; error?: string };
      detail = body.detail || body.error || detail;
    } catch {
      // keep default detail
    }
    throw new ApiError(resp.status, detail);
  }
  return (await resp.json()) as T;
}

export const api = {
  searchLocations: (q: string, signal?: AbortSignal) =>
    requestJson<LocationSuggestion[]>(`/api/v1/routes/search?q=${encodeURIComponent(q)}`, { signal }),

  reverseGeocode: (lat: number, lon: number, signal?: AbortSignal) =>
    requestJson<{ latitude: number; longitude: number; display_name: string }>(
      `/api/v1/routes/reverse?lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lon)}`,
      { signal }
    ),

  planRoute: (payload: RoutePlanRequest, signal?: AbortSignal) =>
    requestJson<RoutePlanResponse>('/api/v1/routes/plan', {
      method: 'POST',
      body: JSON.stringify(payload),
      signal,
    }),

  getNetworkStatus: () => requestJson<NetworkStatusSummary>('/api/v1/network/status'),

  getAlerts: (line?: string | null) =>
    requestJson<ServiceAlert[]>(
      line ? `/api/v1/network/alerts?line=${encodeURIComponent(line)}` : '/api/v1/network/alerts'
    ),

  getLiveTrains: (line?: string | null) =>
    requestJson<LiveTrain[]>(
      line ? `/api/v1/network/trains?line=${encodeURIComponent(line)}` : '/api/v1/network/trains'
    ),

  getAccessibility: () => requestJson<AccessibilitySummary>('/api/v1/network/accessibility'),

  getTrackShapes: () => requestJson<TrackShapesGeoJSON>('/api/v1/network/shapes'),

  getStations: () => requestJson<Station[]>('/api/v1/stations'),

  getStationDetail: (stationId: number) =>
    requestJson<StationDetailResponse>(`/api/v1/stations/${stationId}`),

  getStationArrivals: (stationId: number) =>
    requestJson<StationBoard>(`/api/v1/stations/${stationId}/arrivals`),

  getFavorites: () => requestJson<FavoriteItem[]>('/api/v1/favorites'),

  addFavorite: (payload: { station_id?: number; route_id?: string }) =>
    requestJson<{ success: boolean; id: number; already_exists: boolean }>('/api/v1/favorites', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  removeFavorite: (favoriteId: number) =>
    requestJson<{ success: boolean }>(`/api/v1/favorites/${favoriteId}`, {
      method: 'DELETE',
    }),

  getFavoriteAlerts: () => requestJson<FavoritesAlertsResponse>('/api/v1/favorites/alerts'),

  getCommutes: () => requestJson<SavedCommute[]>('/api/v1/commutes'),

  getLiveCommutes: () => requestJson<CommuteLiveSummary[]>('/api/v1/commutes/live'),

  createCommute: (payload: CommuteCreateRequest) =>
    requestJson<SavedCommute>('/api/v1/commutes', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  deleteCommute: (commuteId: number) =>
    requestJson<{ success: boolean }>(`/api/v1/commutes/${commuteId}`, {
      method: 'DELETE',
    }),
};
