/** Official MTA NYC Subway line color system, trunk grouping, and formatting helpers. */

export const MTA_TRUNK_GROUPS: readonly (readonly string[])[] = [
  ['1', '2', '3'],
  ['4', '5', '6'],
  ['7'],
  ['A', 'C', 'E'],
  ['B', 'D', 'F', 'M'],
  ['G'],
  ['J', 'Z'],
  ['L'],
  ['N', 'Q', 'R', 'W'],
  ['GS', 'FS', 'H', 'SI'],
];

export const ALL_SUBWAY_LINES: readonly string[] = MTA_TRUNK_GROUPS.flat();

export const MTA_COLORS: Record<string, { bg: string; fg: string }> = {
  '1': { bg: '#EE352E', fg: '#FFFFFF' },
  '2': { bg: '#EE352E', fg: '#FFFFFF' },
  '3': { bg: '#EE352E', fg: '#FFFFFF' },
  '4': { bg: '#00933C', fg: '#FFFFFF' },
  '5': { bg: '#00933C', fg: '#FFFFFF' },
  '6': { bg: '#00933C', fg: '#FFFFFF' },
  '6X': { bg: '#00933C', fg: '#FFFFFF' },
  '7': { bg: '#B933AD', fg: '#FFFFFF' },
  '7X': { bg: '#B933AD', fg: '#FFFFFF' },
  A: { bg: '#0039A6', fg: '#FFFFFF' },
  C: { bg: '#0039A6', fg: '#FFFFFF' },
  E: { bg: '#0039A6', fg: '#FFFFFF' },
  B: { bg: '#FF6319', fg: '#FFFFFF' },
  D: { bg: '#FF6319', fg: '#FFFFFF' },
  F: { bg: '#FF6319', fg: '#FFFFFF' },
  FX: { bg: '#FF6319', fg: '#FFFFFF' },
  M: { bg: '#FF6319', fg: '#FFFFFF' },
  G: { bg: '#6CBE45', fg: '#FFFFFF' },
  J: { bg: '#996633', fg: '#FFFFFF' },
  Z: { bg: '#996633', fg: '#FFFFFF' },
  L: { bg: '#A7A9AC', fg: '#FFFFFF' },
  N: { bg: '#FCCC0A', fg: '#111827' },
  Q: { bg: '#FCCC0A', fg: '#111827' },
  R: { bg: '#FCCC0A', fg: '#111827' },
  W: { bg: '#FCCC0A', fg: '#111827' },
  S: { bg: '#808183', fg: '#FFFFFF' },
  GS: { bg: '#808183', fg: '#FFFFFF' },
  FS: { bg: '#808183', fg: '#FFFFFF' },
  H: { bg: '#808183', fg: '#FFFFFF' },
  SI: { bg: '#0039A6', fg: '#FFFFFF' },
  SIR: { bg: '#0039A6', fg: '#FFFFFF' },
};

export function getLineColor(lineId: string): { bg: string; fg: string } {
  const key = lineId.trim().toUpperCase();
  return MTA_COLORS[key] ?? MTA_COLORS[key.charAt(0)] ?? { bg: '#808183', fg: '#FFFFFF' };
}

export function formatLineLabel(lineId: string): string {
  const key = lineId.trim().toUpperCase();
  if (key === 'GS' || key === 'FS' || key === 'H') return 'S';
  return key;
}

export function getLineDisplayName(lineId: string): string {
  const key = lineId.trim().toUpperCase();
  if (key === 'GS') return '42 St Shuttle (S)';
  if (key === 'FS') return 'Franklin Av Shuttle (S)';
  if (key === 'H') return 'Rockaway Park Shuttle (S)';
  if (key === 'SI' || key === 'SIR') return 'Staten Island Railway';
  return `${key} train`;
}

export function formatDistance(meters: number): string {
  if (meters < 1000) return `${Math.round(meters)} m`;
  return `${(meters / 1000).toFixed(2)} km`;
}

export interface PresetTrip {
  label: string;
  origin: { label: string; lat: number; lon: number };
  destination: { label: string; lat: number; lon: number };
}

export const PRESET_TRIPS: readonly PresetTrip[] = [
  {
    label: 'NYU Stern → Times Sq',
    origin: { label: 'NYU Stern School of Business', lat: 40.729, lon: -73.9965 },
    destination: { label: 'Times Square', lat: 40.758, lon: -73.9855 },
  },
  {
    label: 'Downtown BK → Columbia',
    origin: { label: 'NYU Tandon School of Engineering', lat: 40.6942, lon: -73.9866 },
    destination: { label: 'Columbia University', lat: 40.8075, lon: -73.9626 },
  },
  {
    label: 'Williamsburg → Grand Central',
    origin: { label: 'Williamsburg', lat: 40.7145, lon: -73.957 },
    destination: { label: 'Grand Central Terminal', lat: 40.7527, lon: -73.9772 },
  },
  {
    label: 'Barclays Ctr → WTC',
    origin: { label: 'Barclays Center', lat: 40.6826, lon: -73.9754 },
    destination: { label: 'World Trade Center / Oculus', lat: 40.7115, lon: -74.0113 },
  },
];
