/** Single source of truth for navigation. Tested in nav.test.ts. */

export interface RouteDef {
  path: string;
  label: string;
  icon: string;
  blurb: string;
}

export const ROUTES: RouteDef[] = [
  { path: '/', label: 'Dashboard', icon: 'grid', blurb: 'Research overview' },
  { path: '/markets', label: 'Markets', icon: 'candle', blurb: 'Price workspace' },
  { path: '/watchlist', label: 'Watchlist', icon: 'star', blurb: 'Instruments' },
  { path: '/analysis', label: 'AI Analysis', icon: 'spark', blurb: 'Rules readout' },
  { path: '/paper', label: 'Paper vs Index', icon: 'scale', blurb: 'Virtual SIP tracker' },
  { path: '/strategy', label: 'Strategy', icon: 'sliders', blurb: 'Rules & limits' },
  { path: '/history', label: 'Signal History', icon: 'clock', blurb: 'Past evaluations' },
  { path: '/how-it-works', label: 'How it works', icon: 'book', blurb: 'Pipeline guide' },
  { path: '/learning', label: 'Learning', icon: 'book', blurb: 'Learning dashboard' },
  { path: '/settings', label: 'Settings', icon: 'gear', blurb: 'Configuration' },
];

export function routeFor(pathname: string): RouteDef {
  return ROUTES.find((r) => r.path === pathname) ?? ROUTES[0];
}
