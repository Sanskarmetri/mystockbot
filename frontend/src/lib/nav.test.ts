import { describe, expect, it } from 'vitest';
import { ROUTES, routeFor } from './nav';

describe('navigation contract', () => {
  it('defines every application route exactly once', () => {
    const paths = ROUTES.map((r) => r.path).sort();
    expect(paths).toEqual(['/', '/analysis', '/history', '/how-it-works', '/learning', '/markets', '/paper', '/settings', '/strategy', '/watchlist']);
  });

  it('gives every route a label, icon, and blurb', () => {
    for (const r of ROUTES) {
      expect(r.label.length).toBeGreaterThan(0);
      expect(r.icon.length).toBeGreaterThan(0);
      expect(r.blurb.length).toBeGreaterThan(0);
    }
  });

  it('resolves unknown paths to the dashboard', () => {
    expect(routeFor('/nope').path).toBe('/');
    expect(routeFor('/markets').label).toBe('Markets');
  });
});
