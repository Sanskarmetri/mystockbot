import { describe, expect, it } from 'vitest';
import { SIGNAL_META, dayChange, fmtNum, freshnessTone, shortDate } from './format';

describe('fmtNum', () => {
  it('formats numbers and falls back on null', () => {
    expect(fmtNum(1170.3)).toBe('1,170.30');
    expect(fmtNum(null)).toBe('n/a');
    expect(fmtNum(undefined, 1, 'missing')).toBe('missing');
  });
});

describe('dayChange', () => {
  it('computes change from last two valid closes only', () => {
    expect(dayChange([100, 110])).toBeCloseTo(10);
    expect(dayChange([100])).toBeNull();
    expect(dayChange([100, null])).toBeNull();
    expect(dayChange([])).toBeNull();
  });
});

describe('freshnessTone', () => {
  it('maps states explicitly', () => {
    expect(freshnessTone('fresh (x)', false, true)).toBe('fresh');
    expect(freshnessTone('STALE (x)', true, true)).toBe('stale');
    expect(freshnessTone('no data', true, false)).toBe('none');
  });

  it('flags provisional bars fetched before the close, with stale taking precedence', () => {
    expect(freshnessTone('fresh (x)', false, true, true)).toBe('provisional');
    expect(freshnessTone('fresh (x)', false, true, false)).toBe('fresh');
    expect(freshnessTone('STALE (x)', true, true, true)).toBe('stale');
    expect(freshnessTone('no data', true, false, true)).toBe('none');
  });
});

describe('SIGNAL_META', () => {
  it('covers every backend signal with no invented scores', () => {
    expect(Object.keys(SIGNAL_META).sort()).toEqual(['BUY', 'HOLD', 'NO-TRADE', 'SELL']);
    for (const meta of Object.values(SIGNAL_META)) {
      expect(meta.label).toBeTruthy();
      expect(JSON.stringify(meta)).not.toMatch(/confiden|probab/i);
    }
  });
});

describe('shortDate', () => {
  it('handles null and invalid input', () => {
    expect(shortDate(null)).toBe('—');
    expect(shortDate('not-a-date')).toBe('not-a-date');
    expect(shortDate('2026-10-09T03:45:00Z')).toMatch(/2026/);
  });
});
