import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { FreshBadge } from './badges';

describe('FreshBadge', () => {
  it('labels a provisional bar explicitly', () => {
    const html = renderToString(
      <FreshBadge freshness="fresh (10 min old)" stale={false} hasData provisional />,
    );
    expect(html).toContain('Provisional');
    expect(html).not.toContain('>Fresh<');
    expect(html).toContain('15:30 IST');
  });

  it('keeps stale precedence over provisional', () => {
    const html = renderToString(
      <FreshBadge freshness="STALE (3 days old)" stale hasData provisional />,
    );
    expect(html).toContain('Stale');
    expect(html).not.toContain('Provisional');
  });

  it('keeps final/fresh and no-data labels unchanged', () => {
    expect(
      renderToString(<FreshBadge freshness="fresh (1 min old)" stale={false} hasData />),
    ).toContain('Fresh');
    expect(
      renderToString(<FreshBadge freshness="no data" stale hasData={false} />),
    ).toContain('No data');
  });
});
