/** Unified v4 progressive state machine: Commute Hub -> Decide -> Inspect -> Live Track. */

import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import type { Locale } from '../lib/i18n';
import type { BufferProfile, RouteOption, RoutePlanResponse } from '../types/api';

export type ThemeMode = 'light' | 'dark';

export interface EndpointValue {
  label: string;
  lat?: number;
  lon?: number;
}

export interface MapFocusTarget {
  coordinates?: [number, number][];
  center?: [number, number];
  zoom?: number;
  nonce: number;
}

export interface MapPinState {
  lat: number;
  lon: number;
  label: string;
  loading?: boolean;
}

export interface PlanTrigger {
  origin?: EndpointValue;
  destination?: EndpointValue;
  mode?: 'leave_now' | 'arrive_by';
  arriveBy?: string;
  bufferProfile?: BufferProfile;
  accessibleOnly?: boolean;
  nonce: number;
}

interface AppState {
  theme: ThemeMode;
  locale: Locale;
  selectedStationId: number | null;
  statusDrawerOpen: boolean;
  activeLineFilter: string | null;

  // Map layers (calm default: tracks + stations on; city-wide train confetti off unless toggled)
  showTracks: boolean;
  showAllTrains: boolean;
  showStations: boolean;

  // Trip form & decision state
  origin: EndpointValue;
  destination: EndpointValue;
  mode: 'leave_now' | 'arrive_by';
  arriveBy: string;
  bufferProfile: BufferProfile;
  accessibleOnly: boolean;
  formExpanded: boolean;

  planResponse: RoutePlanResponse | null;
  selectedRouteIndex: number;
  inspectingRouteDetail: boolean;
  trackingActive: boolean;
  selectedRoute: RouteOption | null;
  planTrigger: PlanTrigger | null;

  // Actions
  toggleTheme: () => void;
  setLocale: (loc: Locale) => void;
  openStation: (stationId: number | null) => void;
  setStatusDrawerOpen: (open: boolean) => void;
  toggleLineFilter: (line: string | null) => void;
  setShowTracks: (v: boolean) => void;
  setShowAllTrains: (v: boolean) => void;
  setShowStations: (v: boolean) => void;
  setOrigin: (val: EndpointValue) => void;
  setDestination: (val: EndpointValue) => void;
  swapEndpoints: () => void;
  setMode: (m: 'leave_now' | 'arrive_by') => void;
  setArriveBy: (t: string) => void;
  setBufferProfile: (p: BufferProfile) => void;
  setAccessibleOnly: (v: boolean) => void;
  setFormExpanded: (v: boolean) => void;
  setPlanResponse: (res: RoutePlanResponse | null, opts?: { preserveView?: boolean }) => void;
  selectRoute: (idx: number, openDetail?: boolean) => void;
  setInspectingRouteDetail: (v: boolean) => void;
  startTracking: (routeIdx?: number) => void;
  stopTracking: () => void;
  resetToHome: () => void;
  requestPlan: (override?: Omit<PlanTrigger, 'nonce'>) => void;
}

interface MapInteractionState {
  hoveredLegIndex: number | null;
  mapFocus: MapFocusTarget | null;
  mapPin: MapPinState | null;
  setHoveredLegIndex: (idx: number | null) => void;
  focusMapOnCoords: (coords: [number, number][]) => void;
  focusMapOnPoint: (center: [number, number], zoom?: number) => void;
  setMapPin: (pin: MapPinState | null) => void;
}

const AppContext = createContext<AppState | null>(null);
const MapInteractionContext = createContext<MapInteractionState | null>(null);

function detectInitialTheme(): ThemeMode {
  const saved = localStorage.getItem('aot_theme');
  if (saved === 'light' || saved === 'dark') return saved;
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

function detectInitialLocale(): Locale {
  const saved = localStorage.getItem('aot_locale');
  return saved === 'es' ? 'es' : 'en';
}

/** Smart dynamic target arrival time: ~75 minutes from now rounded cleanly to the next 15-min mark. */
function computeSmartDefaultArriveBy(): string {
  const target = new Date(Date.now() + 75 * 60_000);
  const mins = target.getMinutes();
  const rem = mins % 15;
  if (rem !== 0) target.setMinutes(mins + (15 - rem), 0, 0);
  const hh = String(target.getHours()).padStart(2, '0');
  const mm = String(target.getMinutes()).padStart(2, '0');
  return `${hh}:${mm}`;
}

export function AppProvider({ children }: { children: React.ReactNode }) {
  const [theme, setTheme] = useState<ThemeMode>(detectInitialTheme);
  const [locale, setLocaleState] = useState<Locale>(detectInitialLocale);
  const [selectedStationId, setSelectedStationId] = useState<number | null>(null);
  const [statusDrawerOpen, setStatusDrawerOpenState] = useState(false);
  const [activeLineFilter, setActiveLineFilter] = useState<string | null>(null);

  const [showTracks, setShowTracks] = useState(true);
  const [showAllTrains, setShowAllTrains] = useState(false);
  const [showStations, setShowStations] = useState(true);

  const [origin, setOrigin] = useState<EndpointValue>({ label: '' });
  const [destination, setDestination] = useState<EndpointValue>({ label: '' });
  const [mode, setMode] = useState<'leave_now' | 'arrive_by'>('arrive_by');
  const [arriveBy, setArriveBy] = useState<string>(computeSmartDefaultArriveBy);
  const [bufferProfile, setBufferProfile] = useState<BufferProfile>('zero_risk');
  const [accessibleOnly, setAccessibleOnly] = useState(false);
  const [formExpanded, setFormExpanded] = useState(true);

  const [planResponse, setPlanResponseState] = useState<RoutePlanResponse | null>(null);
  const [selectedRouteIndex, setSelectedRouteIndex] = useState(0);
  const [inspectingRouteDetail, setInspectingRouteDetail] = useState(false);
  const [trackingActive, setTrackingActive] = useState(false);
  const [planTrigger, setPlanTrigger] = useState<PlanTrigger | null>(null);

  const [hoveredLegIndex, setHoveredLegIndex] = useState<number | null>(null);
  const [mapFocus, setMapFocus] = useState<MapFocusTarget | null>(null);
  const [mapPin, setMapPin] = useState<MapPinState | null>(null);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
    localStorage.setItem('aot_theme', theme);
  }, [theme]);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'));
  }, []);

  const setLocale = useCallback((loc: Locale) => {
    setLocaleState(loc);
    localStorage.setItem('aot_locale', loc);
  }, []);

  const openStation = useCallback((stationId: number | null) => {
    setSelectedStationId(stationId);
    if (stationId !== null) {
      setStatusDrawerOpenState(false);
      setMapPin(null);
    }
  }, []);

  const setStatusDrawerOpen = useCallback((open: boolean) => {
    setStatusDrawerOpenState(open);
    if (open) {
      setSelectedStationId(null);
      setMapPin(null);
    }
  }, []);

  const toggleLineFilter = useCallback((line: string | null) => {
    setActiveLineFilter((prev) => (line === null ? null : prev === line ? null : line));
  }, []);

  const swapEndpoints = useCallback(() => {
    setOrigin(destination);
    setDestination(origin);
  }, [origin, destination]);

  const setPlanResponse = useCallback(
    (res: RoutePlanResponse | null, opts?: { preserveView?: boolean }) => {
      setPlanResponseState(res);
      setHoveredLegIndex(null);
      if (!opts?.preserveView) {
        setSelectedRouteIndex(0);
        setInspectingRouteDetail(false);
        setTrackingActive(false);
      }
      if (res && res.routes.length > 0) {
        setFormExpanded(false);
        setSelectedStationId(null);
        setStatusDrawerOpenState(false);
        setActiveLineFilter(null);
        setMapPin(null);
      }
    },
    []
  );

  const selectRoute = useCallback((idx: number, openDetail = false) => {
    setSelectedRouteIndex(idx);
    setHoveredLegIndex(null);
    if (openDetail) {
      setInspectingRouteDetail(true);
      setTrackingActive(false);
    }
  }, []);

  const startTracking = useCallback((routeIdx?: number) => {
    if (routeIdx !== undefined) setSelectedRouteIndex(routeIdx);
    setInspectingRouteDetail(false);
    setTrackingActive(true);
    setFormExpanded(false);
    setSelectedStationId(null);
    setStatusDrawerOpenState(false);
  }, []);

  const stopTracking = useCallback(() => {
    setTrackingActive(false);
  }, []);

  const resetToHome = useCallback(() => {
    setPlanResponseState(null);
    setSelectedRouteIndex(0);
    setInspectingRouteDetail(false);
    setTrackingActive(false);
    setFormExpanded(true);
    setSelectedStationId(null);
    setStatusDrawerOpenState(false);
    setActiveLineFilter(null);
    setHoveredLegIndex(null);
    setMapPin(null);
  }, []);

  const requestPlan = useCallback((override?: Omit<PlanTrigger, 'nonce'>) => {
    if (override?.origin) setOrigin(override.origin);
    if (override?.destination) setDestination(override.destination);
    if (override?.mode) setMode(override.mode);
    if (override?.arriveBy) setArriveBy(override.arriveBy);
    if (override?.bufferProfile) setBufferProfile(override.bufferProfile);
    if (override?.accessibleOnly !== undefined) setAccessibleOnly(override.accessibleOnly);
    setSelectedStationId(null);
    setStatusDrawerOpenState(false);
    setPlanTrigger({ ...(override ?? {}), nonce: Date.now() });
  }, []);

  const focusMapOnCoords = useCallback((coordinates: [number, number][]) => {
    setMapFocus({ coordinates, nonce: Date.now() });
  }, []);

  const focusMapOnPoint = useCallback((center: [number, number], zoom = 15.2) => {
    setMapFocus({ center, zoom, nonce: Date.now() });
  }, []);

  const selectedRoute =
    planResponse && planResponse.routes[selectedRouteIndex]
      ? planResponse.routes[selectedRouteIndex]
      : null;

  const appValue = useMemo<AppState>(
    () => ({
      theme,
      locale,
      selectedStationId,
      statusDrawerOpen,
      activeLineFilter,
      showTracks,
      showAllTrains,
      showStations,
      origin,
      destination,
      mode,
      arriveBy,
      bufferProfile,
      accessibleOnly,
      formExpanded,
      planResponse,
      selectedRouteIndex,
      inspectingRouteDetail,
      trackingActive,
      selectedRoute,
      planTrigger,
      toggleTheme,
      setLocale,
      openStation,
      setStatusDrawerOpen,
      toggleLineFilter,
      setShowTracks,
      setShowAllTrains,
      setShowStations,
      setOrigin,
      setDestination,
      swapEndpoints,
      setMode,
      setArriveBy,
      setBufferProfile,
      setAccessibleOnly,
      setFormExpanded,
      setPlanResponse,
      selectRoute,
      setInspectingRouteDetail,
      startTracking,
      stopTracking,
      resetToHome,
      requestPlan,
    }),
    [
      theme,
      locale,
      selectedStationId,
      statusDrawerOpen,
      activeLineFilter,
      showTracks,
      showAllTrains,
      showStations,
      origin,
      destination,
      mode,
      arriveBy,
      bufferProfile,
      accessibleOnly,
      formExpanded,
      planResponse,
      selectedRouteIndex,
      inspectingRouteDetail,
      trackingActive,
      selectedRoute,
      planTrigger,
      toggleTheme,
      setLocale,
      openStation,
      setStatusDrawerOpen,
      toggleLineFilter,
      swapEndpoints,
      setPlanResponse,
      selectRoute,
      startTracking,
      stopTracking,
      resetToHome,
      requestPlan,
    ]
  );

  const mapValue = useMemo<MapInteractionState>(
    () => ({
      hoveredLegIndex,
      mapFocus,
      mapPin,
      setHoveredLegIndex,
      focusMapOnCoords,
      focusMapOnPoint,
      setMapPin,
    }),
    [hoveredLegIndex, mapFocus, mapPin, focusMapOnCoords, focusMapOnPoint]
  );

  return (
    <AppContext.Provider value={appValue}>
      <MapInteractionContext.Provider value={mapValue}>{children}</MapInteractionContext.Provider>
    </AppContext.Provider>
  );
}

export function useAppStore(): AppState {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error('useAppStore must be used inside AppProvider');
  return ctx;
}

export function useMapInteraction(): MapInteractionState {
  const ctx = useContext(MapInteractionContext);
  if (!ctx) throw new Error('useMapInteraction must be used inside AppProvider');
  return ctx;
}
