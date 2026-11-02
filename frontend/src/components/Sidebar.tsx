import { NavLink } from 'react-router-dom';
import { useState } from 'react';
import { ROUTES } from '../lib/nav';
import { Icon, type IconName } from './icons';
import { isDemo } from '../api/source';

function RailIcon({ name }: { name: string }) {
  const Cmp = Icon[name as IconName] ?? Icon.grid;
  return <Cmp />;
}

export function Sidebar({ collapsed, onToggle }: { collapsed: boolean; onToggle: () => void }) {
  const demo = isDemo();
  return (
    <aside
      aria-label="Primary"
      className={`flex shrink-0 flex-col border-r border-white/[0.06] bg-ink-900/60 py-5 backdrop-blur-xl transition-all duration-200 ${
        collapsed ? 'w-[68px] items-center px-2' : 'w-60 px-3'
      }`}
    >
      <div className={`flex items-center gap-2.5 px-2 ${collapsed ? 'flex-col' : ''}`}>
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-[10px] bg-gradient-to-br from-iris-500 to-pulse-400 text-[15px] font-bold text-white">
          M
        </span>
        {!collapsed && (
          <span className="leading-tight">
            <span className="block text-[15px] font-semibold tracking-tight text-mist-100">MyStockBot</span>
            <span className="block text-[11px] text-mist-500">Research terminal</span>
          </span>
        )}
        {demo && !collapsed && (
          <span className="ml-auto rounded-md border border-fuchsia-400/40 bg-fuchsia-500/15 px-1.5 py-0.5 text-[10px] font-bold tracking-wide text-fuchsia-200">
            DEMO
          </span>
        )}
      </div>

      <nav className={`mt-7 flex flex-1 flex-col gap-0.5 ${collapsed ? 'items-center' : ''}`}>
        {ROUTES.map((r) => (
          <NavLink
            key={r.path}
            to={r.path}
            end={r.path === '/'}
            title={r.label}
            aria-label={r.label}
            className={({ isActive }) =>
              `group relative flex items-center gap-3 rounded-[10px] text-sm transition-all duration-150 ${
                collapsed ? 'justify-center p-2.5' : 'px-3 py-2'
              } ${
                isActive
                  ? 'bg-white/[0.07] font-medium text-mist-100'
                  : 'text-mist-500 hover:bg-white/[0.04] hover:text-mist-100'
              }`
            }
          >
            {({ isActive }) => (
              <>
                <span
                  className={`absolute left-0 top-1/2 h-5 w-[3px] -translate-y-1/2 rounded-full bg-gradient-to-b from-iris-400 to-pulse-400 transition-opacity ${
                    isActive ? 'opacity-100' : 'opacity-0 group-hover:opacity-40'
                  }`}
                  aria-hidden
                />
                <span className={isActive ? 'text-iris-300' : ''}>
                  <RailIcon name={r.icon} />
                </span>
                {!collapsed && r.label}
              </>
            )}
          </NavLink>
        ))}
      </nav>

      <button
        onClick={onToggle}
        aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        className="mt-4 hidden rounded-[10px] p-2.5 text-mist-500 transition hover:bg-white/[0.05] hover:text-mist-100 lg:block"
      >
        <span className={`block transition-transform duration-200 ${collapsed ? '' : 'rotate-180'}`}>
          <Icon.chevron />
        </span>
      </button>
    </aside>
  );
}

export function useCollapsedRail(): [boolean, () => void] {
  const [collapsed, setCollapsed] = useState(false);
  return [collapsed, () => setCollapsed((c) => !c)];
}
