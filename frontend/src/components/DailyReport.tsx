import { ds } from '../api/source';
import type { DailyReportEntry, DailyReportResponse } from '../api/types';
import { useFetch } from '../lib/hooks';
import { fmtNum, shortDate } from '../lib/format';
import {
  DAILY_REPORT_DISCLAIMER,
  entryKey,
  fmtTrendStrength,
  ruleCompletionPct,
} from '../lib/dailyReport';
import { ErrorState, Section, Spinner, TableWrap } from './ui';
import { SignalBadge } from './badges';

function RuleBreakdown({ entry }: { entry: DailyReportEntry }) {
  return (
    <details className="disclosure">
      <summary className="cursor-pointer whitespace-nowrap text-xs font-medium text-iris-300">
        Rule breakdown
      </summary>
      <div className="mt-2 min-w-[250px] max-w-[360px] rounded-[10px] border border-white/[0.07] bg-ink-900/60 p-3">
        <p className="text-[11px] font-medium uppercase tracking-wide text-mist-500">
          Passed rules ({entry.conditions_passed.length})
        </p>
        {entry.conditions_passed.length === 0 ? (
          <p className="mt-1 text-xs text-mist-500">None.</p>
        ) : (
          <ul className="mt-1 space-y-1">
            {entry.conditions_passed.map((c) => (
              <li key={c.name} className="text-xs leading-relaxed text-profit-300">
                <span className="font-medium">{c.name}</span>
                <span className="text-mist-300"> — {c.detail}</span>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-3 text-[11px] font-medium uppercase tracking-wide text-mist-500">
          Failed rules ({entry.conditions_failed.length})
        </p>
        {entry.conditions_failed.length === 0 ? (
          <p className="mt-1 text-xs text-mist-500">None.</p>
        ) : (
          <ul className="mt-1 space-y-1">
            {entry.conditions_failed.map((c) => (
              <li key={c.name} className="text-xs leading-relaxed text-caution-200">
                <span className="font-medium">{c.name}</span>
                <span className="text-mist-300"> — {c.detail}</span>
              </li>
            ))}
          </ul>
        )}
        {entry.reasons.length > 0 && (
          <>
            <p className="mt-3 text-[11px] font-medium uppercase tracking-wide text-mist-500">
              Plain-language reasons
            </p>
            <ul className="mt-1 space-y-1">
              {entry.reasons.map((r) => (
                <li key={r} className="text-xs leading-relaxed text-mist-300">
                  {r}
                </li>
              ))}
            </ul>
          </>
        )}
        {entry.risk.notes.length > 0 && (
          <>
            <p className="mt-3 text-[11px] font-medium uppercase tracking-wide text-mist-500">
              Risk notes
            </p>
            <ul className="mt-1 space-y-1">
              {entry.risk.notes.map((n) => (
                <li key={n} className="text-xs leading-relaxed text-caution-200">
                  {n}
                </li>
              ))}
            </ul>
          </>
        )}
        {entry.warnings.length > 0 && (
          <ul className="mt-2 space-y-1">
            {entry.warnings.map((w) => (
              <li key={w} className="text-xs leading-relaxed text-caution-200">
                {w}
              </li>
            ))}
          </ul>
        )}
      </div>
    </details>
  );
}

/** Pure view of the ranked daily report payload (exported for vitest/SSR tests). */
export function DailyReportBody({ report }: { report: DailyReportResponse }) {
  const s = report.settings;
  return (
    <div className="flex flex-col gap-4">
      <div
        className="panel border-caution-300/25 px-4 py-3 text-sm text-caution-200"
        role="note"
      >
        {report.disclaimer || DAILY_REPORT_DISCLAIMER}
      </div>
      <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-mist-500">
        <span>
          Virtual account <span className="text-mist-300">₹{fmtNum(s.account_size, 0)}</span>
        </span>
        <span>
          Risk per idea{' '}
          <span className="text-mist-300">
            {fmtNum(s.risk_per_trade_pct, 2)}% (₹{fmtNum(s.risk_budget, 0)})
          </span>
        </span>
        <span>
          Target <span className="text-mist-300">{fmtNum(s.reward_to_risk, 1)}R</span>
        </span>
        <span>
          Stop <span className="text-mist-300">{fmtNum(s.atr_stop_mult, 1)}× ATR(14)</span>
        </span>
        <span>
          Generated <span className="text-mist-300">{shortDate(report.generated_at)}</span>
        </span>
      </div>

      {report.ranked.length === 0 ? (
        <div className="panel border-caution-300/25 p-4">
          <p className="text-sm font-semibold text-caution-200">No symbols ranked</p>
          <p className="mt-1 text-sm leading-relaxed text-mist-500">
            Watchlist symbols with provisional bars or no stored history are excluded from ranking.
            Nothing is fabricated — fetch post-close daily history first.
          </p>
        </div>
      ) : (
        <TableWrap>
          <table className="w-full min-w-[1080px] border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-white/[0.07] text-[11px] uppercase tracking-wider text-mist-500">
                <th className="px-3 py-2.5 font-medium">Rank</th>
                <th className="px-3 py-2.5 font-medium">Symbol / signal</th>
                <th className="px-3 py-2.5 font-medium">Rules passed</th>
                <th className="px-3 py-2.5 text-right font-medium">Trend strength</th>
                <th className="px-3 py-2.5 text-right font-medium">Latest close</th>
                <th className="px-3 py-2.5 text-right font-medium">ATR stop</th>
                <th className="px-3 py-2.5 text-right font-medium">Position size</th>
                <th className="px-3 py-2.5 text-right font-medium">Target</th>
                <th className="px-3 py-2.5 font-medium">Why</th>
              </tr>
            </thead>
            <tbody>
              {report.ranked.map((entry) => (
                <tr
                  key={entryKey(entry)}
                  className="border-b border-white/[0.04] align-top last:border-0"
                >
                  <td className="px-3 py-3 text-sm font-semibold tabular-nums text-mist-100">
                    #{entry.rank}
                  </td>
                  <td className="px-3 py-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-mist-100">{entry.symbol}</span>
                      <span className="text-[11px] text-mist-500">{entry.exchange}</span>
                      {entry.stale && (
                        <span className="rounded-full border border-caution-300/30 px-1.5 py-0.5 text-[10px] text-caution-200">
                          Stale
                        </span>
                      )}
                    </div>
                    <div className="mt-1">
                      <SignalBadge signal={entry.signal ?? 'NO-TRADE'} />
                    </div>
                  </td>
                  <td className="px-3 py-3">
                    <p className="figure text-sm font-semibold text-mist-100">
                      {entry.rules_passed}/{entry.rules_total}
                    </p>
                    <div className="mt-1.5 h-1.5 w-24 overflow-hidden rounded-full bg-white/[0.06]">
                      <div
                        className="h-full rounded-full bg-iris-400"
                        style={{ width: `${ruleCompletionPct(entry)}%` }}
                      />
                    </div>
                  </td>
                  <td className="px-3 py-3 text-right tabular-nums text-mist-300">
                    {fmtTrendStrength(entry.trend_strength)}
                  </td>
                  <td className="px-3 py-3 text-right tabular-nums text-mist-100">
                    {entry.latest_close != null ? `₹${fmtNum(entry.latest_close)}` : 'n/a'}
                  </td>
                  <td className="px-3 py-3 text-right">
                    <p className="tabular-nums text-mist-100">
                      {entry.risk.stop_loss != null ? `₹${fmtNum(entry.risk.stop_loss)}` : 'n/a'}
                    </p>
                    <p className="mt-0.5 text-[11px] text-mist-500">
                      ATR(14) {entry.risk.atr != null ? `₹${fmtNum(entry.risk.atr)}` : 'n/a'} ·{' '}
                      {fmtNum(entry.risk.atr_stop_mult, 1)}×
                    </p>
                  </td>
                  <td className="px-3 py-3 text-right">
                    <p className="tabular-nums text-mist-100">{entry.risk.position_size} sh</p>
                    <p className="mt-0.5 text-[11px] text-mist-500">
                      ₹{fmtNum(entry.risk.position_value)} ·{' '}
                      {fmtNum(entry.risk.position_pct_of_account, 1)}% of acct
                    </p>
                  </td>
                  <td className="px-3 py-3 text-right">
                    <p className="tabular-nums text-mist-100">
                      {entry.risk.target_price != null
                        ? `₹${fmtNum(entry.risk.target_price)}`
                        : 'n/a'}
                    </p>
                    <p className="mt-0.5 text-[11px] text-mist-500">
                      {entry.risk.target_gain_per_share != null
                        ? `+₹${fmtNum(entry.risk.target_gain_per_share)} · `
                        : ''}
                      {fmtNum(entry.risk.reward_to_risk, 1)}R
                    </p>
                  </td>
                  <td className="px-3 py-3">
                    <RuleBreakdown entry={entry} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableWrap>
      )}

      {report.excluded.length > 0 && (
        <div className="panel border-caution-300/25 p-4">
          <p className="text-xs font-medium uppercase tracking-wide text-caution-200">
            Excluded from ranking ({report.excluded.length})
          </p>
          <ul className="mt-2 space-y-2">
            {report.excluded.map((e) => (
              <li key={entryKey(e)} className="text-xs leading-relaxed text-mist-500">
                <span className="font-semibold text-mist-100">{e.symbol}</span>{' '}
                {e.provisional ? (
                  <span className="rounded-full border border-pulse-400/30 bg-pulse-400/10 px-1.5 py-0.5 text-[10px] font-medium text-pulse-300">
                    Provisional — skipped
                  </span>
                ) : (
                  <span className="rounded-full border border-white/10 px-1.5 py-0.5 text-[10px] font-medium text-mist-300">
                    No stored data
                  </span>
                )}{' '}
                <span>· {e.exclusion_reason || e.reason}</span>
                {e.provisional && (
                  <span> · unfinished session, not ranked until a post-close bar exists</span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      {report.warnings.length > 0 && (
        <ul className="space-y-1">
          {report.warnings.map((w) => (
            <li key={w} className="text-xs leading-relaxed text-caution-200">
              {w}
            </li>
          ))}
        </ul>
      )}

      <p className="border-l-2 border-caution-300/40 pl-3 text-[13px] leading-relaxed text-mist-500">
        Ranking uses mandatory deterministic rule passes (ties broken by trend strength, then
        symbol). Stops are ATR(14)-based, position size = floor(risk budget ÷ stop distance) whole
        shares at the latest close, and targets are reward-to-risk multiples. Long-entry research
        illustration only — not executed, not guaranteed.{' '}
        {DAILY_REPORT_DISCLAIMER}
      </p>
    </div>
  );
}

export function DailyReportView({ report }: { report: DailyReportResponse }) {
  return (
    <Section
      title="Daily stock report"
      hint="Watchlist ranked by rules passed, then trend strength — provisional bars excluded. ATR(14) risk levels from stored daily bars."
    >
      <DailyReportBody report={report} />
    </Section>
  );
}

export function DailyReportSection() {
  const { data, error, loading, retry } = useFetch(() => ds.dailyReport(), []);
  return (
    <Section
      title="Daily stock report"
      hint="Watchlist ranked by rules passed, then trend strength — provisional bars excluded. ATR(14) risk levels from stored daily bars."
    >
      {loading && !data ? (
        <div className="flex flex-col gap-3">
          <div className="panel border-caution-300/25 px-4 py-3 text-sm text-caution-200" role="note">
            {DAILY_REPORT_DISCLAIMER}
          </div>
          <Spinner label="Building daily stock report from stored bars…" />
        </div>
      ) : (
        <>
          {error && <ErrorState message={error} onRetry={retry} />}
          {data && <DailyReportBody report={data} />}
        </>
      )}
    </Section>
  );
}
