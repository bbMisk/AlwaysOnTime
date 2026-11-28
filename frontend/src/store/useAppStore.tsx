/** Centralized reactive state split into AppContext (persistent UI) and MapInteractionContext (high-frequency hover/focus). */

import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import type { Locale } from '../lib/i18n';
import type { RouteOption, RoutePlanResponse } from '../types/api';

export type RailTab = 'plan' | 'live' | 'saved';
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

interface AppState {
  theme: ThemeMode;
  locale: Locale;
  activeTab: RailTab;
  selectedStationId: number | null;
  activeLineFilter: string | null;

  showTracks: boolean;
  showTrains: boolean;
  showStations: boolean;

  origin: EndpointValue;
  destination: EndpointValue;
  mode: 'leave_now' | 'arrive_by';
  arriveBy: string;
  bufferProfile: 'standard' | 'zero_risk';
  accessibleOnly: boolean;
  planResponse: RoutePlanResponse | null;
  selectedRouteIndex: number;
  inspectingRouteDetail: boolean;
  selectedRoute: RouteOption | null;

  toggleTheme: () => void;
  setLocale: (loc: Locale) => void;
  setActiveTab: (tab: RailTab) => void;
  openStation: (stationId: number | null) => void;
  toggleLineFilter: (line: string | null) => void;
  setShowTracks: (v: boolean) => void;
  setShowTrains: (v: boolean) => void;
  setShowStations: (v: boolean) => void;
  setOrigin: (val: EndpointValue) => void;
  setDestination: (val: EndpointValue) => void;
  swapEndpoints: () => void;
  setMode: (m: 'leave_now' | 'arrive_by') => void;
  setArriveBy: (t: string) => void;
  setBufferProfile: (p: 'standard' | 'zero_risk') => void;
  setAccessibleOnly: (v: boolean) => void;
  setPlanResponse: (res: RoutePlanResponse | null) => void;
  selectRoute: (idx: number, openDetail?: boolean) => void;
  setInspectingRouteDetail: (v: boolean) => void;
}

interface MapInteractionState {
  hoveredLegIndex: number | null;
  mapFocus: MapFocusTarget | null;
  setHoveredLegIndex: (idx: number | null) => void;
  focusMapOnCoords: (coords: [number, number][]) => void;
  focusMapOnPoint: (center: [number, number], zoom?: number) => void;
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

export function AppProvider({ children }: { children: React.ReactNode }) {
  const [theme, setTheme] = useState<ThemeMode>(detectInitialTheme);
  const [locale, setLocaleState] = useState<Locale>(detectInitialLocale);
  const [activeTab, setActiveTabState] = useState<RailTab>('plan');
  const [selectedStationId, setSelectedStationId] = useState<number | null>(null);
  const [activeLineFilter, setActiveLineFilter] = useState<string | null>(null);

  const [showTracks, setShowTracks] = useState(true);
  const [showTrains, setShowTrains] = useState(true);
  const [showStations, setShowStations] = useState(true);

  const [origin, setOrigin] = useState<EndpointValue>({ label: '' });
  const [destination, setDestination] = useState<EndpointValue>({ label: '' });
  const [mode, setMode] = useState<'leave_now' | 'arrive_by'>('leave_now');
  const [arriveBy, setArriveBy] = useState<string>('09:00');
  const [bufferProfile, setBufferProfile] = useState<'standard' | 'zero_risk'>('standard');
  const [accessibleOnly, setAccessibleOnly] = useState(false);

  const [planResponse, setPlanResponseState] = useState<RoutePlanResponse | null>(null);
  const [selectedRouteIndex, setSelectedRouteIndex] = useState(0);
  const [inspectingRouteDetail, setInspectingRouteDetail] = useState(false);

  const [hoveredLegIndex, setHoveredLegIndex] = useState<number | null>(null);
  const [mapFocus, setMapFocus] = useState<MapFocusTarget | null>(null);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle('dark', theme === 'dark');
    localStorage.setItem('aot_theme', theme);
  }, [theme]);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'));
  }, []);

  const setLocale = useCallback((loc: Locale) => {
    setLocaleState(loc);
    localStorage.setItem('aot_locale', loc);
  }, []);

  const setActiveTab = useCallback((tab: RailTab) => {
    setActiveTabState(tab);
    setSelectedStationId(null);
  }, []);

  const openStation = useCallback((stationId: number | null) => {
    setSelectedStationId(stationId);
  }, []);

  const toggleLineFilter = useCallback((line: string | null) => {
    setActiveLineFilter((prev) => (line === null ? null : prev === line ? null : line));
  }, []);

  const swapEndpoints = useCallback(() => {
    setOrigin(destination);
    setDestination(origin);
  }, [origin, destination]);

  const setPlanResponse = useCallback((res: RoutePlanResponse | null) => {
    setPlanResponseState(res);
    setSelectedRouteIndex(0);
    setInspectingRouteDetail(false);
    setHoveredLegIndex(null);
    if (res) {
      setSelectedStationId(null);
      setActiveLineFilter(null);
    }
  }, []);

  const selectRoute = useCallback((idx: number, openDetail = false) => {
    setSelectedRouteIndex(idx);
    setHoveredLegIndex(null);
    if (openDetail) setInspectingRouteDetail(true);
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
      activeTab,
      selectedStationId,
      activeLineFilter,
      showTracks,
      showTrains,
      showStations,
      origin,
      destination,
      mode,
      arriveBy,
      bufferProfile,
      accessibleOnly,
      planResponse,
      selectedRouteIndex,
      inspectingRouteDetail,
      selectedRoute,
      toggleTheme,
      setLocale,
      setActiveTab,
      openStation,
      toggleLineFilter,
      setShowTracks,
      setShowTrains,
      setShowStations,
      setOrigin,
      setDestination,
      swapEndpoints,
      setMode,
      setArriveBy,
      setBufferProfile,
      setAccessibleOnly,
      setPlanResponse,
      selectRoute,
      setInspectingRouteDetail,
    }),
    [
      theme,
      locale,
      activeTab,
      selectedStationId,
      activeLineFilter,
      showTracks,
      showTrains,
      showStations,
      origin,
      destination,
      mode,
      arriveBy,
      bufferProfile,
      accessibleOnly,
      planResponse,
      selectedRouteIndex,
      inspectingRouteDetail,
      selectedRoute,
      toggleTheme,
      setLocale,
      setActiveTab,
      openStation,
      toggleLineFilter,
      swapEndpoints,
      setPlanResponse,
      selectRoute,
    ]
  );

  const mapValue = useMemo<MapInteractionState>(
    () => ({
      hoveredLegIndex,
      mapFocus,
      setHoveredLegIndex,
      focusMapOnCoords,
      focusMapOnPoint,
    }),
    [hoveredLegIndex, mapFocus, focusMapOnCoords, focusMapOnPoint]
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
