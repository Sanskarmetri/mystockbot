import { BrowserRouter, NavLink, Route, Routes, useLocation } from 'react-router-dom';
import { Sidebar, useCollapsedRail } from './components/Sidebar';
import { TopBar } from './components/TopBar';
import { ROUTES } from './lib/nav';
import { Icon, type IconName } from './components/icons';
import { Dashboard } from './pages/Dashboard';
import { Markets } from './pages/Markets';
import { Watchlist } from './pages/Watchlist';
import { Analysis } from './pages/Analysis';
import { PaperVsIndex } from './pages/PaperVsIndex';
import { Strategy } from './pages/Strategy';
import { History } from './pages/History';
import { Settings } from './pages/Settings';
import { HowItWorks } from './pages/HowItWorks';
import { LearningDashboard } from './pages/LearningDashboard';
import { isDemo } from './api/source';

/** Route table — exported separately so tests can render every route. */
export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Dashboard />} />
      <Route path="/markets" element={<Markets />} />
      <Route path="/watchlist" element={<Watchlist />} />
      <Route path="/analysis" element={<Analysis />} />
      <Route path="/paper" element={<PaperVsIndex />} />
      <Route path="/strategy" element={<Strategy />} />
      <Route path="/history" element={<History />} />
      <Route path="/how-it-works" element={<HowItWorks />} />
      <Route path="/learning" element={<LearningDashboard />} />
      <Route path="/settings" element={<Settings />} />
      <Route path="*" element={<Dashboard />} />
    </Routes>
  );
}

function MobileNav() {
  return (
    <nav
      aria-label="Primary"
      className="fixed inset-x-0 bottom-0 z-20 border-t border-white/[0.06] bg-ink-950/90 backdrop-blur-xl lg:hidden"
    >
      <div
        className="grid"
        style={{ gridTemplateColumns: `repeat(${ROUTES.length}, minmax(0, 1fr))` }}
      >
        {ROUTES.map((r) => {
          const Cmp = Icon[r.icon as IconName] ?? Icon.grid;
          return (
            <NavLink
              key={r.path}
              to={r.path}
              end={r.path === '/'}
              aria-label={r.label}
              className={({ isActive }) =>
                `flex flex-col items-center gap-0.5 py-2 text-[10px] transition ${
                  isActive ? 'text-iris-300' : 'text-mist-600'
                }`
              }
            >
              <Cmp />
              {r.label.split(' ')[0]}
            </NavLink>
          );
        })}
      </div>
    </nav>
  );
}

function Shell() {
  const [collapsed, toggle] = useCollapsedRail();
  const { pathname } = useLocation();

  return (
    <div className="flex min-h-screen">
      <div className="hidden lg:block">
        <div className="sticky top-0 h-screen">
          <Sidebar collapsed={collapsed} onToggle={toggle} />
        </div>
      </div>
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar />
        <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 pb-24 pt-6 sm:px-6 lg:pb-14">
          {isDemo() && (
            <div
              className="mb-5 rounded-xl border border-fuchsia-400/30 bg-fuchsia-500/[0.07] px-4 py-2.5 text-[13px] text-fuchsia-100"
              role="note"
            >
              <span className="font-bold tracking-wide">DEMO MODE</span>
              <span className="text-fuchsia-100/70">
                {' '}
                — sample fixtures throughout; nothing here is real market data or a recommendation.
              </span>
            </div>
          )}
          <div className="page-enter" key={pathname}>
            <AppRoutes />
          </div>
          <footer className="hairline-t mt-10 flex flex-wrap gap-x-6 gap-y-1 pt-4 text-xs text-mist-600">
            <span>MyStockBot research terminal — experimental strategy, not backtested.</span>
            <span>Manual trades only · NOT EXECUTED — USER DECISION REQUIRED.</span>
          </footer>
        </main>
      </div>
      <MobileNav />
    </div>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <Shell />
    </BrowserRouter>
  );
}
