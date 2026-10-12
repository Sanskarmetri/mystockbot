import { NavLink } from 'react-router-dom';
import { isDemo } from '../api/source';

const LINKS = [
  { to: '/', label: 'Dashboard', end: true },
  { to: '/markets', label: 'Markets' },
  { to: '/watchlist', label: 'Watchlist' },
  { to: '/analysis', label: 'AI Analysis' },
  { to: '/strategy', label: 'Strategy' },
  { to: '/history', label: 'Signal History' },
  { to: '/settings', label: 'Settings' },
];

export function Sidebar({ provider }: { provider: string }) {
  const demo = isDemo();
  return (
    <aside className="flex w-full flex-col gap-4 lg:sticky lg:top-0 lg:h-screen lg:w-64 lg:shrink-0 lg:p-4">
      <div className="glass flex items-center justify-between p-4">
        <div>
          <p className="bg-gradient-to-r from-violet-300 to-sky-300 bg-clip-text text-xl font-bold text-transparent">
            MyStockBot
          </p>
          <p className="text-xs text-slate-400">Research dashboard</p>
        </div>
        {demo && (
          <span className="rounded-md border border-fuchsia-400/40 bg-fuchsia-500/15 px-2 py-0.5 text-xs font-bold text-fuchsia-200">
            DEMO
          </span>
        )}
      </div>
      <nav aria-label="Primary" className="glass flex flex-row gap-1 overflow-x-auto p-2 lg:flex-col">
        {LINKS.map((l) => (
          <NavLink
            key={l.to}
            to={l.to}
            end={l.end}
            className={({ isActive }) =>
              `whitespace-nowrap rounded-lg px-3 py-2 text-sm transition ${
                isActive
                  ? 'bg-violet-500/20 text-violet-100 shadow-[inset_0_0_0_1px_rgba(139,92,246,0.35)]'
                  : 'text-slate-300 hover:bg-slate-500/10 hover:text-white'
              }`
            }
          >
            {l.label}
          </NavLink>
        ))}
      </nav>
      <div className="glass hidden p-4 text-xs text-slate-400 lg:block">
        <p className="font-semibold text-slate-300">Data provider</p>
        <p className="mt-1">{demo ? 'demo fixtures (not real)' : provider || '—'}</p>
        <p className="mt-2">Daily EOD · manual trades only</p>
      </div>
    </aside>
  );
}
