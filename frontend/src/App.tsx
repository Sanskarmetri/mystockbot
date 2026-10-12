import { BrowserRouter, Route, Routes } from 'react-router-dom';
import { useEffect, useState } from 'react';
import { Sidebar } from './components/Sidebar';
import { Dashboard } from './pages/Dashboard';
import { Markets } from './pages/Markets';
import { Watchlist } from './pages/Watchlist';
import { Analysis } from './pages/Analysis';
import { Strategy } from './pages/Strategy';
import { History } from './pages/History';
import { Settings } from './pages/Settings';
import { ds, isDemo } from './api/source';

export function App() {
  const [provider, setProvider] = useState('');
  useEffect(() => {
    ds.health().then((h) => setProvider(h.provider)).catch(() => setProvider('unreachable'));
  }, []);

  return (
    <BrowserRouter>
      <div className="mx-auto flex min-h-screen max-w-7xl flex-col gap-4 p-3 lg:flex-row lg:p-4">
        <Sidebar provider={provider} />
        <main className="min-w-0 flex-1 pb-10">
          {isDemo() && (
            <div className="mb-4 rounded-xl border border-fuchsia-400/40 bg-fuchsia-500/10 p-3 text-sm text-fuchsia-100" role="note">
              <span className="font-bold">DEMO MODE</span> — every number on every page is a built-in
              sample fixture. Nothing here is real market data and nothing is a recommendation.
              Set <span className="font-mono">VITE_DEMO=false</span> to use the real backend.
            </div>
          )}
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/markets" element={<Markets />} />
            <Route path="/watchlist" element={<Watchlist />} />
            <Route path="/analysis" element={<Analysis />} />
            <Route path="/strategy" element={<Strategy />} />
            <Route path="/history" element={<History />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="*" element={<Dashboard />} />
          </Routes>
          <footer className="mt-8 text-xs text-slate-500">
            MyStockBot research dashboard — experimental strategy, not backtested. Manual trades only.
            Execution status everywhere: NOT EXECUTED — USER DECISION REQUIRED.
          </footer>
        </main>
      </div>
    </BrowserRouter>
  );
}
