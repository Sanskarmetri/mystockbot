import { describe, expect, it } from 'vitest';
import { DEMO, demo } from './demo';

/**
 * Demo isolation contract: fixtures are always flagged and can never be
 * mistaken for production data paths (which live in client.ts only).
 */
describe('demo isolation', () => {
  it('is flagged DEMO', () => {
    expect(DEMO).toBe(true);
    expect(demo.flag).toBe(true);
  });

  it('demo signal is never presented as real', async () => {
    const res = await demo.evaluate();
    expect(res.data_source).toBe('demo');
    expect(res.warnings.join(' ')).toMatch(/DEMO/);
    expect(res.execution_status).toBe('NOT EXECUTED — USER DECISION REQUIRED');
  });

  it('demo bars carry the demo source', async () => {
    const bars = await demo.bars();
    expect(bars.bars.length).toBeGreaterThan(0);
    expect(new Set(bars.bars.map((b) => b.source))).toEqual(new Set(['demo']));
  });
});
