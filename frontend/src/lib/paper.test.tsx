import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { demo } from '../api/demo';
import type { PaperSummary } from '../api/types';
import { PaperSummaryView } from '../pages/PaperVsIndex';
import {
  INDEX_AHEAD_MESSAGE,
  PAPER_DISCLAIMER,
  fmtSignedPct,
  paperChartPoints,
  paperCostRatioPct,
  paperLeaderLabel,
  returnSpreadPp,
  showIndexAheadMessage,
} from './paper';

describe('paper display helpers', () => {
  it('formats signed percentages and cost ratios', () => {
    expect(fmtSignedPct(2.27)).toBe('+2.27%');
    expect(fmtSignedPct(-1.4)).toBe('-1.40%');
    expect(fmtSignedPct(0)).toBe('0.00%');
    expect(fmtSignedPct(null)).toBe('—');
    expect(returnSpreadPp(6.76, 1.81)).toBeCloseTo(-4.95);
    expect(paperCostRatioPct(67.8, 3000)).toBeCloseTo(2.26);
    expect(paperCostRatioPct(10, 0)).toBe(0);
  });

  it('maps leader states and chart points', async () => {
    const s = await demo.paperSummary();
    expect(paperLeaderLabel(s)).toBe('Index SIP is ahead');
    expect(showIndexAheadMessage(s)).toBe(true);
    expect(paperLeaderLabel({ ...s, leader: 'picks', index_ahead: false })).toBe('Bot picks are ahead');
    expect(paperLeaderLabel({ ...s, leader: 'tie', index_ahead: false })).toBe('Both tracks are tied');
    expect(paperLeaderLabel({ ...s, status: 'insufficient_data' })).toBe('Not enough data yet');
    expect(showIndexAheadMessage({ ...s, status: 'insufficient_data' })).toBe(false);
    expect(paperChartPoints(s.tracks.index.snapshots)).toEqual([
      { time: '2026-10-30', value: 1010 },
      { time: '2026-11-30', value: 2030 },
      { time: '2026-12-21', value: 3068 },
    ]);
  });
});

describe('PaperSummaryView', () => {
  it('renders benchmark, virtual-money disclaimer, and the index-ahead notice', async () => {
    const html = renderToString(<PaperSummaryView summary={await demo.paperSummary()} />);
    expect(html).toContain(PAPER_DISCLAIMER);
    expect(html).toContain(INDEX_AHEAD_MESSAGE);
    expect(html).toContain('Nifty 50');
    expect(html).toContain('Index SIP is ahead');
    expect(html).toContain('Benchmark');
    expect(html).toContain('Max drawdown');
    expect(html).toContain('Bot picks');
    expect(html).toContain('DEMO fixture');
    expect(html).not.toContain('undefined');
  });

  it('omits the index-ahead notice when picks lead', async () => {
    const base = await demo.paperSummary();
    const picksLead: PaperSummary = {
      ...base,
      leader: 'picks',
      index_ahead: false,
      behind_message: '',
      summary_line: 'Bot picks are ahead: 5.00% vs index SIP 2.00% (difference 3.00 pp).',
    };
    const html = renderToString(<PaperSummaryView summary={picksLead} />);
    expect(html).toContain('Bot picks are ahead');
    expect(html).not.toContain(INDEX_AHEAD_MESSAGE);
    expect(html).toContain(PAPER_DISCLAIMER);
  });

  it('shows an honest insufficient-data state without fake numbers', async () => {
    const base = await demo.paperSummary();
    const empty = {
      ...base,
      status: 'insufficient_data' as const,
      leader: 'insufficient_data' as const,
      index_ahead: false,
      behind_message: '',
      summary_line: 'Not enough stored data to compare the two paper tracks.',
      tracks: {
        index: { ...base.tracks.index, invested: 0, current_value: 0, snapshots: [], holdings: [] },
        picks: { ...base.tracks.picks, invested: 0, current_value: 0, snapshots: [], holdings: [] },
      },
      warnings: ['index proxy NIFTYBEES (NSE) has no stored daily bars'],
    };
    const html = renderToString(<PaperSummaryView summary={empty} />);
    expect(html).toContain('Not enough stored history yet');
    expect(html).toContain('No monthly snapshots yet');
    expect(html).not.toContain(INDEX_AHEAD_MESSAGE);
  });

  it('demo fixture is flagged and isolated', async () => {
    const s = await demo.paperSummary();
    expect(s.demo).toBe(true);
    expect(s.warnings.join(' ')).toMatch(/DEMO/);
    expect(s.disclaimer).toBe(PAPER_DISCLAIMER);
  });
});
