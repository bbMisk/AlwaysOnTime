import { describe, expect, it } from 'vitest';
import { ALL_SUBWAY_LINES, formatDistance, formatLineLabel, getLineColor } from './mta';
import { t } from './i18n';

describe('MTA color & formatting utilities', () => {
  it('returns high-contrast dark text on yellow BMT Broadway lines', () => {
    for (const line of ['N', 'Q', 'R', 'W']) {
      expect(getLineColor(line)).toEqual({ bg: '#FCCC0A', fg: '#111827' });
    }
  });

  it('normalizes shuttle labels to S', () => {
    expect(formatLineLabel('GS')).toBe('S');
    expect(formatLineLabel('FS')).toBe('S');
    expect(formatLineLabel('H')).toBe('S');
    expect(formatLineLabel('A')).toBe('A');
  });

  it('formats meters and kilometers cleanly', () => {
    expect(formatDistance(420)).toBe('420 m');
    expect(formatDistance(1450)).toBe('1.45 km');
  });

  it('covers all 26 canonical NYC subway lines', () => {
    expect(ALL_SUBWAY_LINES.length).toBe(26);
  });
});

describe('i18n translations', () => {
  it('resolves EN and ES strings', () => {
    expect(t('en', 'arriveBy')).toBe('Arrive by');
    expect(t('es', 'arriveBy')).toBe('Llegar a las');
  });
});
