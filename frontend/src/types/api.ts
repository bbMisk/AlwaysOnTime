/** Strict TypeScript contracts mirroring backend Pydantic v2 OpenAPI schemas. */

export type LineHealthStatus =
  | 'GOOD SERVICE'
  | 'PLANNED WORK'
  | 'SERVICE CHANGE'
  | 'DELAYS'
  | 'SUSPENDED';

export type AlertSeverity = 'error' | 'warning' | 'info';

export interface Station {
  id: number;
  gtfs_stop_id: string;
  complex_id: string | null;
  name: string;
  borough: string;
  branch_line: string;
  latitude: number;
  longitude: number;
  lines: string[];
  accessible: number;
  ada_notes: string;
  north_label: string;
  south_label: string;
}

export interface StationEntrance {
  id: number;
  station_id: number;
  gtfs_stop_id: string;
  latitude: number;
  longitude: number;
  description: string;
  entrance_type: string;
  accessible: boolean;
  entry_allowed: boolean;
  exit_allowed: boolean;
}

export interface Arrival {
  route_id: string;
  base_route_id: string;
  minutes_away: number;
  arrival_time: string;
  arrival_timestamp: number;
  direction: string;
  direction_label: string;
  destination: string;
  trip_id: string;
  stop_id: string;
  color: string;
  text_color: string;
  estimated: boolean;
}

export interface StationBoard {
  station_id: number;
  gtfs_stop_id: string;
  station_name: string;
  north_label: string;
  south_label: string;
  northbound: Arrival[];
  southbound: Arrival[];
  other: Arrival[];
  updated_at: string;
}

export interface ServiceAlert {
  id: string;
  header: string;
  description: string;
  alert_type: string;
  category: LineHealthStatus;
  severity: AlertSeverity;
  lines: string[];
  affected_stops: string[];
  is_active: boolean;
  updated_at: number;
}

export interface ElevatorOutage {
  station: string;
  normalized_station: string;
  lines: string[];
  equipment: string;
  equipment_type: 'Elevator' | 'Escalator' | 'Other';
  is_elevator: boolean;
  ada: boolean;
  serving: string;
  reason: string;
  outage_date: string;
  estimated_return: string;
  upcoming: boolean;
  maintenance: boolean;
}

export interface StationDetailResponse {
  station: Station;
  entrances: StationEntrance[];
  siblings: Station[];
  board: StationBoard;
  alerts: ServiceAlert[];
  elevator_outages: ElevatorOutage[];
}

export interface LiveTrain {
  id: string;
  route_id: string;
  base_route_id: string;
  station_id: number;
  station_name: string;
  gtfs_stop_id: string;
  direction: string;
  direction_label: string;
  status: string;
  latitude: number;
  longitude: number;
  color: string;
  text_color: string;
  timestamp: number | null;
}

export interface LineStatus {
  line: string;
  status: LineHealthStatus;
  severity: 'good' | 'info' | 'warning' | 'error';
  color: string;
  text_color: string;
  alert_count: number;
  headline: string;
}

export interface NetworkStatusSummary {
  overall_status: string;
  lines: LineStatus[];
  counts: {
    good_service: number;
    delays: number;
    service_change: number;
    planned_work: number;
    suspended: number;
  };
  active_alert_count: number;
  live_train_count: number;
  updated_at: string;
}

export interface AccessibilitySummary {
  total_stations: number;
  accessible_stations: number;
  fully_accessible: number;
  partially_accessible: number;
  active_elevator_outages: number;
  active_escalator_outages: number;
  outages: ElevatorOutage[];
}

export interface GeoPoint {
  latitude: number;
  longitude: number;
  display_name: string;
}

export interface LocationSuggestion {
  display_name: string;
  name: string;
  subtitle: string;
  latitude: number;
  longitude: number;
  kind: 'station' | 'landmark' | 'address';
  station_id: number | null;
  lines: string[];
  accessible: boolean;
}

export type BufferProfile = 'tight' | 'standard' | 'zero_risk';

export interface RoutePlanRequest {
  origin: string;
  destination: string;
  origin_lat?: number;
  origin_lon?: number;
  dest_lat?: number;
  dest_lon?: number;
  accessible_only: boolean;
  mode: 'leave_now' | 'arrive_by';
  arrive_by?: string;
  buffer_profile: BufferProfile;
}

export interface RouteStop {
  id: number;
  gtfs_stop_id: string;
  name: string;
  coordinates: [number, number];
}

export interface RouteLeg {
  line: string;
  alternative_lines: string[];
  color: string;
  text_color: string;
  from_station_id: number;
  from_station: string;
  to_station_id: number;
  to_station: string;
  direction: string;
  direction_label: string;
  stop_count: number;
  stops: RouteStop[];
  geometry: [number, number][];
  duration_min: number;
  transfer_min: number;
  transfer_from: string | null;
}

export interface EndpointStationInfo {
  id: number;
  gtfs_stop_id: string;
  name: string;
  borough: string;
  accessible: boolean;
  coordinates: [number, number];
  entrance_coordinates: [number, number];
  entrance_description: string;
  lines: string[];
  walk_distance_m: number;
  walk_time_min: number;
  walk_geometry: [number, number][];
}

export interface CatchabilityInfo {
  status: 'comfortable' | 'brisk' | 'tight' | 'risk' | 'estimated';
  label: string;
  buffer_min: number;
}

export interface LeaveByPlan {
  mode: 'leave_now' | 'arrive_by';
  leave_by_time: string;
  estimated_arrival_time: string;
  backup_arrival_time: string | null;
  target_arrival_time: string | null;
  early_margin_min: number | null;
  backup_meets_target: boolean | null;
  buffer_applied_min: number;
  missed_train_slip_min: number;
  leave_by_epoch: number | null;
  estimated_arrival_epoch: number | null;
  backup_arrival_epoch: number | null;
  target_arrival_epoch: number | null;
}

export interface RouteDelayNotice {
  line: string;
  status: string;
  category: LineHealthStatus;
  severity: AlertSeverity;
  header: string;
  description: string;
}

export interface RouteElevatorNotice {
  station: string;
  equipment: string;
  serving: string;
  reason: string;
  ada: boolean;
}

export interface RouteOption {
  id: string;
  strategy: 'safest' | 'fastest' | 'least_walking' | 'contingency' | 'alternative';
  strategy_name: string;
  strategy_badges: string[];
  reliability_score: number;
  reliability_reasons: string[];
  catchability: CatchabilityInfo;
  leave_by: LeaveByPlan;
  origin_station: EndpointStationInfo;
  destination_station: EndpointStationInfo;
  trains: Arrival[];
  segments: RouteLeg[];
  transfer_count: number;
  direct_line: boolean;
  lines_used: string[];
  total_walking_m: number;
  time_breakdown: {
    walking_min: number;
    wait_min: number;
    subway_min: number;
    total_min: number;
  };
  headway: {
    avg_gap_min: number;
    max_gap_min: number;
  };
  delays: RouteDelayNotice[];
  elevator_alerts: RouteElevatorNotice[];
}

export interface RoutePlanResponse {
  origin: GeoPoint;
  destination: GeoPoint;
  accessible_only: boolean;
  mode: 'leave_now' | 'arrive_by';
  arrive_by: string | null;
  direct_walk_hint: {
    distance_m: number;
    duration_min: number;
  } | null;
  routes: RouteOption[];
  generated_at: string;
}

export interface FavoriteItem {
  id: number;
  station_id: number | null;
  gtfs_stop_id: string | null;
  station_name: string | null;
  borough: string | null;
  accessible: boolean;
  route_id: string | null;
  lines: string[];
  latitude: number | null;
  longitude: number | null;
}

export interface MatchedElevatorOutage extends ElevatorOutage {
  matched_station: string;
  station_id: number;
}

export interface FavoritesAlertsResponse {
  has_favorites: boolean;
  watched_lines: string[];
  alerts: ServiceAlert[];
  elevator_outages: MatchedElevatorOutage[];
}

export interface SavedCommute {
  id: number;
  name: string;
  origin_label: string;
  origin_lat: number;
  origin_lon: number;
  dest_label: string;
  dest_lat: number;
  dest_lon: number;
  mode: 'leave_now' | 'arrive_by';
  arrive_by: string;
  buffer_profile: BufferProfile;
  accessible_only: boolean;
}

export interface CommuteCreateRequest {
  name: string;
  origin_label: string;
  origin_lat: number;
  origin_lon: number;
  dest_label: string;
  dest_lat: number;
  dest_lon: number;
  mode: 'leave_now' | 'arrive_by';
  arrive_by: string;
  buffer_profile: BufferProfile;
  accessible_only: boolean;
}

export interface CommuteLiveSummary {
  commute: SavedCommute;
  leave_by_time: string;
  leave_by_epoch: number | null;
  estimated_arrival_time: string;
  backup_arrival_time: string | null;
  backup_meets_target: boolean | null;
  total_min: number | null;
  reliability_score: number | null;
  lines: string[];
  status_tone: 'clear' | 'caution' | 'delayed' | 'unavailable';
  headline: string;
}

export interface TrackShapesGeoJSON {
  type: 'FeatureCollection';
  features: Array<{
    type: 'Feature';
    properties: {
      shape_id: string;
      line_id: string;
      color: string;
    };
    geometry: {
      type: 'LineString';
      coordinates: [number, number][];
    };
  }>;
}
