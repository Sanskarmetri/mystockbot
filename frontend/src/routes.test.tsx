import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { ROUTES } from './lib/nav';
import { AppRoutes } from './App';

/**
 * SSR render check: every route must render real markup without crashing.
 * useFetch effects do not run in renderToString, so no network is touched —
 * this verifies structure, not live data.
 */
describe('application routes', () => {
  for (const r of ROUTES) {
    it(`renders ${r.path} (${r.label})`, () => {
      const html = renderToString(
        <MemoryRouter initialEntries={[r.path]}>
          <AppRoutes />
        </MemoryRouter>,
      );
      expect(html.length).toBeGreaterThan(200);
      expect(html).toContain('<h1');
    });
  }

  it('renders unknown paths as the dashboard fallback', () => {
    const html = renderToString(
      <MemoryRouter initialEntries={['/definitely-not-a-route']}>
        <AppRoutes />
      </MemoryRouter>,
    );
    expect(html).toContain('MyStockBot');
  });
});
