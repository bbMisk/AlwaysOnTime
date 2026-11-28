import { useEffect, useMemo, useRef } from 'react';
import maplibregl from 'maplibre-gl';
import type { FeatureCollection, GeoJsonProperties, Geometry } from 'geojson';
import { useQuery } from '@tanstack/react-query';
import { api } from '../../api/client';
import { useAppStore, useMapInteraction } from '../../store/useAppStore';
import type { LiveTrain, RouteOption, Station, StationEntrance, TrackShapesGeoJSON } from '../../types/api';

const MAP_STYLES = {
  light: 'https://tiles.openfreemap.org/styles/positron',
  dark: 'https://tiles.openfreemap.org/styles/dark',
} as const;

const EMPTY_FC: FeatureCollection = { type: 'FeatureCollection', features: [] };

function stationsToGeoJSON(stations: Station[], lineFilter: string | null): FeatureCollection {
  const filtered = lineFilter ? stations.filter((s) => s.lines.includes(lineFilter)) : stations;
  return {
    type: 'FeatureCollection',
    features: filtered.map((s) => ({
      type: 'Feature',
      properties: {
        id: s.id,
        name: s.name,
        lines: s.lines.join(' '),
        accessible: s.accessible,
      },
      geometry: {
        type: 'Point',
        coordinates: [s.longitude, s.latitude],
      },
    })),
  };
}

function trainsToGeoJSON(trains: LiveTrain[], lineFilter: string | null): FeatureCollection {
  const filtered = lineFilter
    ? trains.filter((t) => t.base_route_id === lineFilter || t.route_id === lineFilter)
    : trains;
  return {
    type: 'FeatureCollection',
    features: filtered.map((t) => ({
      type: 'Feature',
      properties: {
        id: t.id,
        route_id: t.route_id,
        station_id: t.station_id,
        station_name: t.station_name,
        status: t.status,
        direction_label: t.direction_label,
        color: t.color,
        text_color: t.text_color,
      },
      geometry: {
        type: 'Point',
        coordinates: [t.longitude, t.latitude],
      },
    })),
  };
}

function buildRouteOverlay(
  route: RouteOption | null,
  originCoords: [number, number] | null,
  destCoords: [number, number] | null
): {
  walks: FeatureCollection;
  legs: FeatureCollection;
  stops: FeatureCollection;
  endpoints: FeatureCollection;
} {
  if (!route || !originCoords || !destCoords) {
    return { walks: EMPTY_FC, legs: EMPTY_FC, stops: EMPTY_FC, endpoints: EMPTY_FC };
  }

  const walkFeatures: FeatureCollection<Geometry, GeoJsonProperties>['features'] = [];
  if (route.origin_station.walk_geometry.length >= 2) {
    walkFeatures.push({
      type: 'Feature',
      properties: { kind: 'origin_walk' },
      geometry: { type: 'LineString', coordinates: route.origin_station.walk_geometry },
    });
  }
  if (route.destination_station.walk_geometry.length >= 2) {
    walkFeatures.push({
      type: 'Feature',
      properties: { kind: 'dest_walk' },
      geometry: { type: 'LineString', coordinates: route.destination_station.walk_geometry },
    });
  }

  const legFeatures = route.segments.map((seg, idx) => ({
    type: 'Feature' as const,
    properties: {
      leg_idx: idx,
      line: seg.line,
      color: seg.color,
    },
    geometry: {
      type: 'LineString' as const,
      coordinates: seg.geometry,
    },
  }));

  const stopFeatures: FeatureCollection['features'] = [];
  route.segments.forEach((seg, segIdx) => {
    seg.stops.forEach((st, stIdx) => {
      const isTransfer = segIdx > 0 && stIdx === 0;
      const isTerminal = stIdx === 0 || stIdx === seg.stops.length - 1;
      stopFeatures.push({
        type: 'Feature',
        properties: {
          id: st.id,
          name: st.name,
          line: seg.line,
          color: seg.color,
          kind: isTransfer ? 'transfer' : isTerminal ? 'terminal' : 'stop',
        },
        geometry: { type: 'Point', coordinates: st.coordinates },
      });
    });
  });

  const endpointFeatures: FeatureCollection['features'] = [
    {
      type: 'Feature',
      properties: { kind: 'origin' },
      geometry: { type: 'Point', coordinates: originCoords },
    },
    {
      type: 'Feature',
      properties: { kind: 'destination' },
      geometry: { type: 'Point', coordinates: destCoords },
    },
  ];

  return {
    walks: { type: 'FeatureCollection', features: walkFeatures },
    legs: { type: 'FeatureCollection', features: legFeatures },
    stops: { type: 'FeatureCollection', features: stopFeatures },
    endpoints: { type: 'FeatureCollection', features: endpointFeatures },
  };
}

function entrancesToGeoJSON(entrances: StationEntrance[]): FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: entrances.map((ent) => ({
      type: 'Feature',
      properties: {
        description: ent.description,
        accessible: ent.accessible ? 1 : 0,
      },
      geometry: { type: 'Point', coordinates: [ent.longitude, ent.latitude] },
    })),
  };
}

function getRailPadding(): maplibregl.PaddingOptions {
  const isDesktop = window.innerWidth >= 768;
  return isDesktop
    ? { left: 448, right: 64, top: 88, bottom: 64 }
    : { left: 32, right: 32, top: 72, bottom: Math.round(window.innerHeight * 0.44) };
}

function setSourceData(map: maplibregl.Map | null, loaded: boolean, id: string, data: FeatureCollection) {
  if (!map || !loaded) return;
  (map.getSource(id) as maplibregl.GeoJSONSource | undefined)?.setData(data);
}

export function SubwayMap() {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const styleLoadedRef = useRef(false);
  const lastStyleThemeRef = useRef<string>('');

  const {
    theme,
    showTracks,
    showTrains,
    showStations,
    activeLineFilter,
    planResponse,
    selectedRoute,
    selectedStationId,
    openStation,
  } = useAppStore();

  const { hoveredLegIndex, mapFocus } = useMapInteraction();

  const { data: trackShapes } = useQuery({
    queryKey: ['network-shapes'],
    queryFn: api.getTrackShapes,
    staleTime: Infinity,
  });

  const { data: stations = [] } = useQuery({
    queryKey: ['stations-all'],
    queryFn: api.getStations,
    staleTime: Infinity,
  });

  const { data: liveTrains = [] } = useQuery({
    queryKey: ['live-trains'],
    queryFn: () => api.getLiveTrains(null),
    staleTime: 15_000,
    refetchInterval: 25_000,
  });

  const { data: stationDetail } = useQuery({
    queryKey: ['station-detail', selectedStationId],
    queryFn: () => api.getStationDetail(selectedStationId!),
    enabled: selectedStationId !== null,
  });

  const filteredShapes = useMemo<TrackShapesGeoJSON>(() => {
    if (!trackShapes) return { type: 'FeatureCollection', features: [] };
    if (!activeLineFilter) return trackShapes;
    return {
      type: 'FeatureCollection',
      features: trackShapes.features.filter((f) => f.properties.line_id === activeLineFilter),
    };
  }, [trackShapes, activeLineFilter]);

  const stationsGeo = useMemo(
    () => stationsToGeoJSON(stations, activeLineFilter),
    [stations, activeLineFilter]
  );

  const trainsGeo = useMemo(
    () => trainsToGeoJSON(liveTrains, activeLineFilter),
    [liveTrains, activeLineFilter]
  );

  const routeOverlay = useMemo(
    () =>
      buildRouteOverlay(
        selectedRoute,
        planResponse ? [planResponse.origin.longitude, planResponse.origin.latitude] : null,
        planResponse ? [planResponse.destination.longitude, planResponse.destination.latitude] : null
      ),
    [selectedRoute, planResponse]
  );

  const entrancesGeo = useMemo(
    () => (stationDetail ? entrancesToGeoJSON(stationDetail.entrances) : EMPTY_FC),
    [stationDetail]
  );

  // Latest data snapshot ref so `style.load` re-hydrates cleanly on theme switch
  const latestSnapshot = {
    filteredShapes,
    stationsGeo,
    trainsGeo,
    routeOverlay,
    entrancesGeo,
    showTracks,
    showTrains,
    showStations,
    hasActiveRoute: Boolean(selectedRoute),
    activeLineFilter,
    hoveredLegIndex,
    theme,
  };
  const latestRef = useRef(latestSnapshot);
  latestRef.current = latestSnapshot;

  function installLayers(map: maplibregl.Map) {
    const cur = latestRef.current;
    const isDark = cur.theme === 'dark';

    const ensureSource = (id: string, data: FeatureCollection) => {
      const existing = map.getSource(id) as maplibregl.GeoJSONSource | undefined;
      if (existing) {
        existing.setData(data);
      } else {
        map.addSource(id, { type: 'geojson', data });
      }
    };

    ensureSource('aot-tracks', cur.filteredShapes as unknown as FeatureCollection);
    ensureSource('aot-stations', cur.stationsGeo);
    ensureSource('aot-trains', cur.trainsGeo);
    ensureSource('aot-entrances', cur.entrancesGeo);
    ensureSource('aot-route-walks', cur.routeOverlay.walks);
    ensureSource('aot-route-legs', cur.routeOverlay.legs);
    ensureSource('aot-route-stops', cur.routeOverlay.stops);
    ensureSource('aot-route-endpoints', cur.routeOverlay.endpoints);

    if (!map.getLayer('aot-tracks-line')) {
      map.addLayer({
        id: 'aot-tracks-line',
        type: 'line',
        source: 'aot-tracks',
        layout: {
          'line-cap': 'round',
          'line-join': 'round',
          visibility: cur.showTracks ? 'visible' : 'none',
        },
        paint: {
          'line-color': ['get', 'color'],
          'line-width': ['interpolate', ['linear'], ['zoom'], 10, 1.4, 13, 2.4, 16, 4],
          'line-opacity': cur.hasActiveRoute ? 0.14 : cur.activeLineFilter ? 0.85 : isDark ? 0.52 : 0.45,
        },
      });
    }

    if (!map.getLayer('aot-stations-circle')) {
      map.addLayer({
        id: 'aot-stations-circle',
        type: 'circle',
        source: 'aot-stations',
        layout: { visibility: cur.showStations ? 'visible' : 'none' },
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 10.5, 2.2, 13, 4.2, 16, 6.5],
          'circle-color': isDark ? '#18191f' : '#ffffff',
          'circle-stroke-width': ['case', ['>=', ['get', 'accessible'], 1], 2, 1.2],
          'circle-stroke-color': [
            'case',
            ['>=', ['get', 'accessible'], 1],
            '#10b981',
            isDark ? '#a1a1aa' : '#3f3f46',
          ],
          'circle-opacity': cur.hasActiveRoute ? 0.35 : 0.92,
        },
      });
    }

    if (!map.getLayer('aot-trains-circle')) {
      map.addLayer({
        id: 'aot-trains-circle',
        type: 'circle',
        source: 'aot-trains',
        layout: { visibility: cur.showTrains ? 'visible' : 'none' },
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 10.5, 4.5, 13, 7, 16, 9.5],
          'circle-color': ['get', 'color'],
          'circle-stroke-color': isDark ? '#09090b' : '#ffffff',
          'circle-stroke-width': 1.5,
          'circle-opacity': cur.hasActiveRoute ? 0.25 : 0.95,
        },
      });
    }

    if (!map.getLayer('aot-entrances-circle')) {
      map.addLayer({
        id: 'aot-entrances-circle',
        type: 'circle',
        source: 'aot-entrances',
        paint: {
          'circle-radius': 6,
          'circle-color': ['case', ['==', ['get', 'accessible'], 1], '#10b981', '#52525b'],
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 2,
        },
      });
    }

    if (!map.getLayer('aot-route-walks-line')) {
      map.addLayer({
        id: 'aot-route-walks-line',
        type: 'line',
        source: 'aot-route-walks',
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: {
          'line-color': isDark ? '#e4e4e7' : '#27272a',
          'line-width': 3.5,
          'line-dasharray': [1.6, 2.2],
          'line-opacity': 0.85,
        },
      });
    }

    if (!map.getLayer('aot-route-legs-casing')) {
      map.addLayer({
        id: 'aot-route-legs-casing',
        type: 'line',
        source: 'aot-route-legs',
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: {
          'line-color': isDark ? '#09090b' : '#ffffff',
          'line-width': 9,
          'line-opacity': 0.92,
        },
      });
    }

    if (!map.getLayer('aot-route-legs-line')) {
      map.addLayer({
        id: 'aot-route-legs-line',
        type: 'line',
        source: 'aot-route-legs',
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: {
          'line-color': ['get', 'color'],
          'line-width': 5.2,
          'line-opacity': 1,
        },
      });
    }

    if (!map.getLayer('aot-route-stops-circle')) {
      map.addLayer({
        id: 'aot-route-stops-circle',
        type: 'circle',
        source: 'aot-route-stops',
        paint: {
          'circle-radius': ['match', ['get', 'kind'], 'transfer', 7.5, 'terminal', 6.2, 4.0],
          'circle-color': ['match', ['get', 'kind'], 'transfer', '#ffffff', ['get', 'color']],
          'circle-stroke-width': ['match', ['get', 'kind'], 'transfer', 3, 2],
          'circle-stroke-color': ['match', ['get', 'kind'], 'transfer', '#09090b', '#ffffff'],
        },
      });
    }

    if (!map.getLayer('aot-route-endpoints-circle')) {
      map.addLayer({
        id: 'aot-route-endpoints-circle',
        type: 'circle',
        source: 'aot-route-endpoints',
        paint: {
          'circle-radius': 8.5,
          'circle-color': ['match', ['get', 'kind'], 'origin', '#10b981', '#ef4444'],
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 3,
        },
      });
    }
  }

  // Mount MapLibre GL instance once
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: MAP_STYLES[theme],
      center: [-73.982, 40.735],
      zoom: 12.1,
      pitchWithRotate: false,
      attributionControl: { compact: true },
    });

    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'bottom-right');
    lastStyleThemeRef.current = theme;
    mapRef.current = map;

    map.on('style.load', () => {
      styleLoadedRef.current = true;
      installLayers(map);
    });

    const interactiveLayers = ['aot-route-stops-circle', 'aot-stations-circle', 'aot-trains-circle'];
    const queryHit = (pt: maplibregl.Point) => {
      const present = interactiveLayers.filter((id) => Boolean(map.getLayer(id)));
      if (present.length === 0) return [];
      const pad = 10;
      return map.queryRenderedFeatures(
        [
          [pt.x - pad, pt.y - pad],
          [pt.x + pad, pt.y + pad],
        ],
        { layers: present }
      );
    };

    map.on('click', (e) => {
      const hits = queryHit(e.point);
      if (hits.length === 0) return;

      const stationHit =
        hits.find((f) => f.layer.id === 'aot-route-stops-circle') ??
        hits.find((f) => f.layer.id === 'aot-stations-circle');
      if (stationHit && stationHit.properties?.id !== undefined) {
        openStation(Number(stationHit.properties.id));
        return;
      }

      const trainHit = hits.find((f) => f.layer.id === 'aot-trains-circle');
      if (trainHit && trainHit.geometry.type === 'Point') {
        const p = trainHit.properties ?? {};
        const coords = trainHit.geometry.coordinates as [number, number];
        const wrap = document.createElement('div');
        wrap.style.fontSize = '12px';
        wrap.style.lineHeight = '1.45';

        const row = document.createElement('div');
        row.style.display = 'flex';
        row.style.alignItems = 'center';
        row.style.gap = '6px';
        row.style.marginBottom = '2px';

        const bullet = document.createElement('span');
        bullet.textContent = String(p.route_id ?? '');
        bullet.style.cssText = `display:inline-flex;align-items:center;justify-content:center;width:20px;height:20px;border-radius:999px;background:${String(p.color ?? '#808183')};color:${String(p.text_color ?? '#ffffff')};font-weight:700;font-size:11px;`;

        const title = document.createElement('strong');
        title.textContent = String(p.station_name ?? '');
        row.append(bullet, title);

        const sub = document.createElement('div');
        sub.style.opacity = '0.78';
        sub.textContent = `${String(p.status ?? '')} · ${String(p.direction_label ?? '')}`;

        wrap.append(row, sub);
        new maplibregl.Popup({ closeButton: false, offset: 12 })
          .setLngLat(coords)
          .setDOMContent(wrap)
          .addTo(map);
      }
    });

    // rAF-throttled hover cursor check avoids 120Hz queryRenderedFeatures calls
    let rafId = 0;
    let pendingPt: maplibregl.Point | null = null;
    map.on('mousemove', (e) => {
      pendingPt = e.point;
      if (rafId) return;
      rafId = window.requestAnimationFrame(() => {
        rafId = 0;
        if (!pendingPt || !styleLoadedRef.current) return;
        const hits = queryHit(pendingPt);
        map.getCanvas().style.cursor = hits.length > 0 ? 'pointer' : '';
      });
    });

    return () => {
      if (rafId) window.cancelAnimationFrame(rafId);
      styleLoadedRef.current = false;
      map.remove();
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Switch OpenFreeMap vector style cleanly on theme toggle
  useEffect(() => {
    const map = mapRef.current;
    if (!map || lastStyleThemeRef.current === theme) return;
    lastStyleThemeRef.current = theme;
    styleLoadedRef.current = false;
    map.setStyle(MAP_STYLES[theme]);
  }, [theme]);

  // Granular per-source sync effects — each dataset updates WebGL independently
  useEffect(() => {
    setSourceData(mapRef.current, styleLoadedRef.current, 'aot-tracks', filteredShapes as unknown as FeatureCollection);
  }, [filteredShapes]);

  useEffect(() => {
    setSourceData(mapRef.current, styleLoadedRef.current, 'aot-stations', stationsGeo);
  }, [stationsGeo]);

  useEffect(() => {
    setSourceData(mapRef.current, styleLoadedRef.current, 'aot-trains', trainsGeo);
  }, [trainsGeo]);

  useEffect(() => {
    setSourceData(mapRef.current, styleLoadedRef.current, 'aot-entrances', entrancesGeo);
  }, [entrancesGeo]);

  useEffect(() => {
    const map = mapRef.current;
    const loaded = styleLoadedRef.current;
    setSourceData(map, loaded, 'aot-route-walks', routeOverlay.walks);
    setSourceData(map, loaded, 'aot-route-legs', routeOverlay.legs);
    setSourceData(map, loaded, 'aot-route-stops', routeOverlay.stops);
    setSourceData(map, loaded, 'aot-route-endpoints', routeOverlay.endpoints);
  }, [routeOverlay]);

  // Layer visibility & route-dimming opacity sync
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !styleLoadedRef.current) return;
    const hasRoute = Boolean(selectedRoute);
    if (map.getLayer('aot-tracks-line')) {
      map.setLayoutProperty('aot-tracks-line', 'visibility', showTracks ? 'visible' : 'none');
      map.setPaintProperty(
        'aot-tracks-line',
        'line-opacity',
        hasRoute ? 0.14 : activeLineFilter ? 0.85 : theme === 'dark' ? 0.52 : 0.45
      );
    }
    if (map.getLayer('aot-stations-circle')) {
      map.setLayoutProperty('aot-stations-circle', 'visibility', showStations ? 'visible' : 'none');
      map.setPaintProperty('aot-stations-circle', 'circle-opacity', hasRoute ? 0.35 : 0.92);
    }
    if (map.getLayer('aot-trains-circle')) {
      map.setLayoutProperty('aot-trains-circle', 'visibility', showTrains ? 'visible' : 'none');
      map.setPaintProperty('aot-trains-circle', 'circle-opacity', hasRoute ? 0.25 : 0.95);
    }
  }, [showTracks, showTrains, showStations, selectedRoute, activeLineFilter, theme]);

  // GPU-only route leg hover highlight (zero GeoJSON serialization!)
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !styleLoadedRef.current) return;
    if (map.getLayer('aot-route-legs-line')) {
      map.setPaintProperty(
        'aot-route-legs-line',
        'line-opacity',
        hoveredLegIndex === null ? 1 : ['case', ['==', ['get', 'leg_idx'], hoveredLegIndex], 1, 0.28]
      );
    }
    if (map.getLayer('aot-route-legs-casing')) {
      map.setPaintProperty(
        'aot-route-legs-casing',
        'line-opacity',
        hoveredLegIndex === null ? 0.92 : ['case', ['==', ['get', 'leg_idx'], hoveredLegIndex], 0.95, 0.24]
      );
    }
  }, [hoveredLegIndex]);

  // Auto-fit map bounds whenever selected route changes
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !selectedRoute || !planResponse) return;
    const pts: [number, number][] = [
      [planResponse.origin.longitude, planResponse.origin.latitude],
      [planResponse.destination.longitude, planResponse.destination.latitude],
      ...selectedRoute.segments.flatMap((s) => s.geometry),
    ];
    if (pts.length < 2) return;
    const bounds = pts.reduce(
      (acc, pt) => acc.extend(pt),
      new maplibregl.LngLatBounds(pts[0], pts[0])
    );
    map.fitBounds(bounds, { padding: getRailPadding(), duration: 650, maxZoom: 15.5 });
  }, [selectedRoute, planResponse]);

  // Smooth flyTo when selecting a station on the map or search
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !stationDetail) return;
    map.flyTo({
      center: [stationDetail.station.longitude, stationDetail.station.latitude],
      zoom: Math.max(map.getZoom(), 15.2),
      padding: getRailPadding(),
      duration: 550,
    });
  }, [stationDetail]);

  // Imperative focus requests from itinerary leg clicks
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapFocus) return;
    if (mapFocus.coordinates && mapFocus.coordinates.length >= 2) {
      const bounds = mapFocus.coordinates.reduce(
        (acc, pt) => acc.extend(pt),
        new maplibregl.LngLatBounds(mapFocus.coordinates[0], mapFocus.coordinates[0])
      );
      map.fitBounds(bounds, { padding: getRailPadding(), duration: 500, maxZoom: 16.5 });
    } else if (mapFocus.center) {
      map.flyTo({
        center: mapFocus.center,
        zoom: mapFocus.zoom ?? 15.2,
        padding: getRailPadding(),
        duration: 500,
      });
    }
  }, [mapFocus]);

  return <div ref={containerRef} className="fixed inset-0 w-full h-full" />;
}
