/**
 * Browser-local, payload-grounded Learning Assistant.
 *
 * Deliberately dependency-free: no fetch, no external AI API, no keys, no
 * rate limits and no paid calls. Every answer is derived from the
 * LearningSummaryResponse already loaded for /learning. Unsupported questions
 * get an honest fallback instead of a guess.
 */
import type {
  LearningFrozenPaperTrack,
  LearningProfile,
  LearningSectionBase,
  LearningSummaryResponse,
  LearningTimingStage,
} from '../api/types';
import { fmtNum } from './format';

export type LearningIntent =
  | 'daily_ml'
  | 'leakage'
  | 'intraday'
  | 'time'
  | 'scale'
  | 'frozen'
  | 'limits'
  | 'change_mind'
  | 'overview'
  | 'demo'
  | 'advice'
  | 'greeting'
  | 'thanks'
  | 'fallback';

export interface LearningAssistantAnswer {
  text: string;
  intent: LearningIntent;
  /** true when the reply is based on the saved payload (including missing status) */
  grounded: boolean;
  followUps: string[];
}

export interface LearningVibeStat {
  label: string;
  value: string;
}

export interface LearningVibe {
  headline: string;
  subline: string;
  emoji: string;
  stats: LearningVibeStat[];
}

export const LEARNING_STARTER_PROMPTS = [
  'Give me the vibe check',
  'What survived correction?',
  'Why is leakage bad?',
  'Did intraday survive costs?',
  "What's the frozen test status?",
  'What are the limits?',
];

export const LEARNING_ASSISTANT_DISCLAIMER =
  'Educational analysis, not investment advice. Past performance does not predict future results.';

const FALLBACK_CHANGE_MIND = [
  'A model beats all baselines after costs.',
  'It survives multiple-testing correction.',
  'It holds up in frozen forward data over 3–6 months.',
];

const MODEL_LABELS: Record<string, string> = {
  logistic_regression: 'Logistic regression',
  random_forest: 'Random forest',
  gradient_boosting: 'Gradient boosting',
};

const SCALE_METHOD_LABELS: Record<string, string> = {
  python_loop: 'Python loop',
  pandas_vectorized: 'pandas',
  numpy_vectorized: 'NumPy',
};

const STAGE_DISPLAY_ORDER = ['fetch', 'feature_build', 'training', 'walk_forward', 'evaluation'];

const FOLLOW_UPS: Record<LearningIntent, string[]> = {
  overview: ['What survived correction?', 'What would change your mind?'],
  daily_ml: ['What would change your mind?', 'What are the limits?'],
  leakage: ['What are the limits?', 'What would change your mind?'],
  intraday: ['What are the limits?', 'What would change your mind?'],
  scale: ['Where did the time go?', 'Is this demo data?'],
  time: ['How fast is pandas vs NumPy?', "What's the frozen test status?"],
  frozen: ['What are the limits?', 'What would change your mind?'],
  limits: ['Give me the vibe check', 'What survived correction?'],
  demo: ['Give me the vibe check', 'How fast is pandas vs NumPy?'],
  change_mind: ['What survived correction?', "What's the frozen test status?"],
  advice: ['What are the limits?', 'Give me the vibe check'],
  greeting: ['Give me the vibe check', 'What would change your mind?'],
  thanks: ['What survived correction?', 'Give me the vibe check'],
  fallback: ['Give me the vibe check', 'What survived correction?'],
};

/* ---------- small numeric/display helpers ---------- */

function finite(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

function pct(value: number | null | undefined, digits = 1): string {
  return finite(value) ? `${(value * 100).toFixed(digits)}%` : '—';
}

function signedPct(value: number | null | undefined, digits = 2): string {
  return finite(value) ? `${value > 0 ? '+' : ''}${value.toFixed(digits)}%` : '—';
}

function signedPp(value: number | null | undefined, digits = 2): string {
  return finite(value) ? `${value > 0 ? '+' : ''}${value.toFixed(digits)} pp` : '—';
}

function seconds(value: number | null | undefined): string {
  if (!finite(value)) return '—';
  return value >= 1 ? `${value.toFixed(2)} s` : `${(value * 1000).toFixed(1)} ms`;
}

function rowsLabel(value: number): string {
  if (value >= 1_000_000 && value % 1_000_000 === 0) return `${value / 1_000_000}M`;
  if (value >= 1_000 && value % 1_000 === 0) return `${value / 1_000}k`;
  return value.toLocaleString('en-IN');
}

function sessionsLabel(value: number | Record<string, number> | null | undefined): string {
  if (value == null) return '—';
  if (typeof value === 'number') return finite(value) ? String(value) : '—';
  const entries = Object.entries(value).filter(([, n]) => finite(n));
  if (entries.length === 0) return '—';
  const unique = new Set(entries.map(([, n]) => n));
  if (unique.size === 1) return String(entries[0][1]);
  return entries.map(([sym, n]) => `${sym} ${n}`).join(', ');
}

function fmtList(items?: string[] | null, max = 8): string {
  const clean = (items ?? []).filter((item) => typeof item === 'string' && item.trim().length > 0);
  if (clean.length === 0) return '';
  const shown = clean.slice(0, max).join(', ');
  return clean.length > max ? `${shown} +${clean.length - max} more` : shown;
}

function plural(count: number, singular: string, pluralForm = `${singular}s`): string {
  return `${fmtNum(count, 0, '—')} ${count === 1 ? singular : pluralForm}`;
}

function modelLabel(name: string): string {
  return MODEL_LABELS[name] || name.replace(/_/g, ' ');
}

function isReady(section?: LearningSectionBase | null): boolean {
  return (
    !!section &&
    section.available !== false &&
    section.status !== 'not generated yet' &&
    section.status !== 'not_generated'
  );
}

/* ---------- section readiness (mirrors the dashboard view) ---------- */

function hasDaily(payload: LearningSummaryResponse): boolean {
  return isReady(payload.daily_ml) && payload.daily_ml.combinations_tested != null;
}

function hasLeakage(payload: LearningSummaryResponse): boolean {
  return isReady(payload.leakage_demo) && Object.keys(payload.leakage_demo.results ?? {}).length > 0;
}

function hasIntraday(payload: LearningSummaryResponse): boolean {
  return isReady(payload.intraday) && Object.keys(payload.intraday.by_model ?? {}).length > 0;
}

function orderedStages(profile?: LearningProfile | null): LearningTimingStage[] {
  if (!profile) return [];
  const stages = profile.stages ?? {};
  const artifactOrder = profile.stage_order?.length
    ? profile.stage_order
    : Object.keys(stages);
  const order = [
    ...STAGE_DISPLAY_ORDER.filter((key) => stages[key]),
    ...artifactOrder.filter((key) => stages[key] && !STAGE_DISPLAY_ORDER.includes(key)),
  ];
  return order.map((key) => stages[key]).filter((stage): stage is LearningTimingStage => !!stage);
}

function hasTime(payload: LearningSummaryResponse): boolean {
  const profile = payload.pipeline_profile || payload.where_time_goes;
  return isReady(profile) && orderedStages(profile).length > 0;
}

function scaleView(payload: LearningSummaryResponse): {
  rows: NonNullable<LearningSummaryResponse['scale_benchmark']['results']>;
  keys: string[];
} {
  const section = payload.scale_benchmark;
  const rows = section.results ?? [];
  const methods = section.methods ?? {};
  const methodOrder = ['python_loop', 'pandas_vectorized', 'numpy_vectorized'];
  const keys = [
    ...methodOrder.filter((m) => rows.some((r) => r.timings_seconds && m in (r.timings_seconds || {}))),
    ...Object.keys(methods).filter((m) => !methodOrder.includes(m)),
  ];
  return { rows, keys };
}

function hasScale(payload: LearningSummaryResponse): boolean {
  const { rows, keys } = scaleView(payload);
  return isReady(payload.scale_benchmark) && rows.length > 0 && keys.length > 0;
}

function hasFrozen(payload: LearningSummaryResponse): boolean {
  const section = payload.frozen_forward_test;
  return isReady(section) && !!section.frozen_on && !!section.status_label;
}

function hasLimits(payload: LearningSummaryResponse): boolean {
  return isReady(payload.limits);
}

/* ---------- intent detection ---------- */

type MatchIntent = Exclude<LearningIntent, 'fallback'>;

const INTENT_ORDER: MatchIntent[] = [
  'change_mind',
  'leakage',
  'intraday',
  'scale',
  'frozen',
  'time',
  'daily_ml',
  'limits',
  'overview',
  'demo',
  'advice',
  'greeting',
  'thanks',
];

const INTENT_PATTERNS: Record<MatchIntent, RegExp[]> = {
  change_mind: [
    /change (?:your|my|our) mind/,
    /what would (?:change|convince|persuade)/,
    /decision rule/,
    /3 things|three things/,
    /real edge/,
    /all three/,
    /when should i trust/,
    /what would make .* believe/,
  ],
  leakage: [
    /leak(?:age|y|ed|ing)?/,
    /shuffle/,
    /future[ -]?(?:data|feature)/,
    /what not to do/,
    /honest/,
    /baseline/,
    /inflat/,
    /cheat/,
    /too good/,
    /accuracy trap/,
  ],
  intraday: [
    /intraday/,
    /gross (?:return|vs)/,
    /\bgross\b/,
    /net return/,
    /cost drag/,
    /brokerage/,
    /slippage/,
    /\bstt\b/,
    /5m|5-minute|five minute/,
    /\bcosts?\b/,
    /after cost/,
    /trading cost/,
    /sessions?|symbols evaluated/,
  ],
  scale: [
    /\bscale\b/,
    /benchmark/,
    /pandas/,
    /numpy/,
    /python/,
    /vectori[sz]/,
    /row counts?|rows/,
    /synthetic/,
    /\bfast(?:er|est)?\b|speed/,
    /plain python/,
  ],
  frozen: [
    /frozen/,
    /forward test|forward/,
    /\bpaper\b|paper (?:portfolio|result|track|vs|versus)/,
    /nifty/,
    /nifty.*benchmark|benchmark.*nifty/,
    /\boos\b|out[ -]of[ -]sample/,
    /freeze/,
    /awaiting/,
    /horizon/,
    /transaction cost/,
  ],
  time: [
    /\btime\b/,
    /where.*(?:go|spent|spend)/,
    /wall[ -]?clock/,
    /stage timings?|\bstages?\b/,
    /pipeline profile|\bprofile\b/,
    /slowest|\bslow\b|bottleneck|takes? longest|duration/,
    /how long/,
    /training|fetch|feature build/,
  ],
  daily_ml: [
    /daily/,
    /raw.*correct|correct.*raw/,
    /corrected? (?:pass|count|bar|surviv)/,
    /surviv.*correct|correct.*surviv/,
    /multiple[ -]?test/,
    /benjamini|bonferroni|\bbh\b/,
    /chance/,
    /overfit|data snoop|p[ -]?hack/,
    /\bpass(?:es|ed|ing)?\b/,
    /raw (?:pass|winner|signal)/,
    /surviv/,
    /combinations tested/,
  ],
  limits: [
    /\blimits?\b/,
    /caveat/,
    /survivorship|survivor/,
    /\bbias\b/,
    /small (?:intraday )?sample|sample size/,
    /yahoo/,
    /unofficial/,
    /explainab/,
    /feature importance|importance.*caus|not causation/,
    /weakness|flaw|what.*wrong|trust|reliable|provisional/,
  ],
  overview: [
    /what(?:'s| is| are).*(?:dashboard|page|here|summary)/,
    /overview|summar(?:y|ize|ise)|recap/,
    /tl;?dr|too long/,
    /big picture|main takeaway|key takeaway/,
    /vibe check|\bvibe\b/,
    /what.*(?:show|cover|learn)/,
    /what(?:'s| is) this(?: page| dashboard)?\??$/,
  ],
  demo: [
    /\bdemo\b/,
    /fixture/,
    /fake|made[ -]?up|real data|real analysis|real results/,
    /data policy/,
    /is (?:this|it) real/,
    /simulat/,
  ],
  advice: [
    /should i (?:buy|sell|invest|trade)/,
    /buy or sell|what should i buy|good (?:buy|investment)|price target/,
    /recommend.*(?:stock|trade|buy|sell|investment)/,
    /place (?:an |a )?order|execute.*trade|trade for me|make me money/,
    /stock tip|investment advice|financial advice|disclaimer/,
  ],
  greeting: [
    /^(?:hi|hello|hey|yo|sup|namaste|hola|howdy|good (?:morning|afternoon|evening))\b/,
    /what can you do|how do you work|what can i ask|^help\b|who are you/,
  ],
  thanks: [/^(?:thanks|thank you|thx|ty|cool|nice|got it|ok(?:ay)?|awesome|love it)\b/],
};

const OUT_OF_SCOPE_PATTERNS: RegExp[] = [
  /\b(?:weather|news|joke|poem|recipe|translate|homework|essay|travel|movie|song|game)\b/,
  /\b(?:write|generate|debug|fix)\b.*\b(?:code|script|program|function|sql|regex)\b/,
  /\b(?:python|javascript|typescript|java|c\+\+)\s+(?:script|code|program)\b/,
];

function normalizeQuestion(question: string): string {
  return question
    .toLowerCase()
    .replace(/[’‘]/g, "'")
    .replace(/[“”]/g, '"')
    .replace(/\s+/g, ' ')
    .trim();
}

function detectIntent(question: string): LearningIntent {
  if (OUT_OF_SCOPE_PATTERNS.some((pattern) => pattern.test(question))) return 'fallback';
  let best: LearningIntent | null = null;
  let bestScore = 0;
  for (const intent of INTENT_ORDER) {
    let score = 0;
    for (const pattern of INTENT_PATTERNS[intent]) {
      if (pattern.test(question)) score += 1;
    }
    if (score > bestScore) {
      best = intent;
      bestScore = score;
    }
  }
  return best ?? 'fallback';
}

/* ---------- reply builders ---------- */

function missingAnswer(intent: LearningIntent, label: string, followUps: string[]): LearningAssistantAnswer {
  return {
    intent,
    grounded: true,
    text: `${label} is not generated yet in this payload, so there are no saved numbers for me to explain. Run the matching research script and refresh, or ask about another section that has data.`,
    followUps,
  };
}

function fallbackAnswer(): LearningAssistantAnswer {
  return {
    intent: 'fallback',
    grounded: false,
    text:
      "I couldn't match that to the saved learning summary, so I won't guess. I only answer from this page's payload — no external AI API, no live data, and no trade recommendations or order actions.\n" +
      'Try one of the prompts below, or ask about the correction check, leakage trap, intraday costs, stage timing, the synthetic scale test, frozen models, limits, or the decision rule.',
    followUps: FOLLOW_UPS.fallback,
  };
}

function greetingAnswer(): LearningAssistantAnswer {
  return {
    intent: 'greeting',
    grounded: true,
    text:
      "Hey! I'm your local Learning Assistant ✨\n" +
      'I only read the saved learning summary for this page and answer from its numbers — no external AI API, no key, no paid calls, no rate limits, and no order buttons.\n' +
      'Ask about the correction check, the leakage trap, intraday costs, stage timing, the synthetic scale test, frozen models, limits, or the decision rule.',
    followUps: FOLLOW_UPS.greeting,
  };
}

function thanksAnswer(): LearningAssistantAnswer {
  return {
    intent: 'thanks',
    grounded: true,
    text: 'Anytime! Ask another question about the saved learning summary whenever you want.',
    followUps: FOLLOW_UPS.thanks,
  };
}

function adviceAnswer(payload: LearningSummaryResponse): LearningAssistantAnswer {
  const disclaimer = payload.disclaimer || LEARNING_ASSISTANT_DISCLAIMER;
  return {
    intent: 'advice',
    grounded: true,
    text:
      "I can't give investment advice, recommend trades, or place orders — this page is educational only.\n" +
      `${disclaimer}\n` +
      'I can explain what the saved learning summary shows, including its limits and what would change the conclusion.',
    followUps: FOLLOW_UPS.advice,
  };
}

function dailyMLAnswer(payload: LearningSummaryResponse): LearningAssistantAnswer {
  const section = payload.daily_ml;
  if (!hasDaily(payload)) return missingAnswer('daily_ml', 'The daily ML comparison', FOLLOW_UPS.daily_ml);
  const combos = section.combinations_tested;
  const raw = section.raw_passing_count;
  const corrected = section.corrected_passing_count;
  const lines: string[] = [];
  const stats: string[] = [];
  if (finite(combos)) stats.push(`${fmtNum(combos, 0)} symbol × model combinations were tested`);
  if (finite(raw)) stats.push(`${fmtNum(raw, 0)} passed the raw bar`);
  if (finite(corrected)) stats.push(`${fmtNum(corrected, 0)} survived multiple-testing correction`);
  if (stats.length > 0) lines.push(`${stats.join('; ')}.`);
  if (section.chance_note) lines.push(`Chance check: ${section.chance_note}.`);
  if (section.takeaway && (!section.chance_note || !section.takeaway.includes(section.chance_note))) {
    lines.push(section.takeaway);
  }
  const rawSymbols = fmtList(section.raw_passing_symbols);
  if (rawSymbols) lines.push(`Raw passes: ${rawSymbols}.`);
  const correctedSymbols = fmtList(section.corrected_passing_symbols);
  if (correctedSymbols) {
    lines.push(`Still standing after correction: ${correctedSymbols}.`);
  } else if (finite(corrected) && corrected === 0) {
    lines.push('Nothing cleared the corrected bar, so every raw pass is treated as unconfirmed.');
  }
  const mt = section.multiple_testing;
  if (mt && typeof mt.method === 'string') {
    const alpha = finite(mt.alpha) ? ` at alpha ${mt.alpha}` : '';
    lines.push(`Correction method: ${mt.method.replace(/_/g, ' ')}${alpha}.`);
  }
  if (section.survivorship_bias_warning) lines.push(`Bias warning: ${section.survivorship_bias_warning}`);
  if (lines.length === 0) lines.push('The section is marked available, but it does not include any saved counts.');
  return { intent: 'daily_ml', grounded: true, text: lines.join('\n'), followUps: FOLLOW_UPS.daily_ml };
}

function leakageAnswer(payload: LearningSummaryResponse): LearningAssistantAnswer {
  const section = payload.leakage_demo;
  if (!hasLeakage(payload)) return missingAnswer('leakage', 'The leakage demo', FOLLOW_UPS.leakage);
  const results = section.results ?? {};
  const preferred = ['honest_walk_forward', 'leak_random_shuffle', 'leak_future_feature'];
  const keys = [
    ...preferred.filter((key) => results[key]),
    ...Object.keys(results).filter((key) => !preferred.includes(key)),
  ];
  const lines: string[] = [];
  if (section.warning) lines.push(section.warning);
  if (section.takeaway && section.takeaway !== section.warning) lines.push(section.takeaway);
  for (const key of keys) {
    const row = results[key];
    if (!row) continue;
    const fallbackLabel =
      key === 'honest_walk_forward'
        ? 'Honest walk-forward'
        : key === 'leak_random_shuffle'
          ? 'Random shuffle leak'
          : key === 'leak_future_feature'
            ? 'Future-feature leak'
            : key.replace(/_/g, ' ');
    const extras: string[] = [];
    if (finite(row.accuracy_inflation_vs_honest)) {
      extras.push(`+${(row.accuracy_inflation_vs_honest * 100).toFixed(1)} pp vs honest`);
    }
    if (row.leaked_feature) extras.push(`leaked feature: ${row.leaked_feature}`);
    lines.push(
      `${row.label || fallbackLabel} — ${pct(row.accuracy)} accuracy${
        extras.length ? ` (${extras.join('; ')})` : ''
      }.`,
    );
  }
  if (section.artifact_takeaway && !lines.includes(section.artifact_takeaway)) {
    lines.push(section.artifact_takeaway);
  }
  return { intent: 'leakage', grounded: true, text: lines.join('\n'), followUps: FOLLOW_UPS.leakage };
}

function intradayAnswer(payload: LearningSummaryResponse): LearningAssistantAnswer {
  const section = payload.intraday;
  if (!hasIntraday(payload)) return missingAnswer('intraday', 'The intraday report', FOLLOW_UPS.intraday);
  const entries = Object.entries(section.by_model ?? {});
  const lines: string[] = [];
  if (section.takeaway) lines.push(section.takeaway);
  for (const [name, row] of entries) {
    const gross = row.gross_return_pct ?? row.mean_gross_return_pct;
    const net = row.net_return_pct ?? row.mean_return_pct;
    const drag = row.cost_drag_pct ?? row.mean_cost_drag_pct;
    const bits = [`gross ${signedPct(gross)}`, `net ${signedPct(net)}`, `cost drag ${signedPp(drag)}`];
    const meta: string[] = [];
    if (finite(row.total_trades)) meta.push(`${fmtNum(row.total_trades, 0)} trades`);
    if (finite(row.symbols)) meta.push(`${fmtNum(row.symbols, 0)} symbols`);
    if (finite(row.mean_oos_accuracy)) meta.push(`OOS accuracy ${pct(row.mean_oos_accuracy)}`);
    lines.push(`${modelLabel(name)}: ${bits.join(', ')}${meta.length ? ` (${meta.join(', ')})` : ''}.`);
  }
  const sample = section.sample;
  const sampleBits: string[] = [];
  const symbolCount = sample?.symbols ?? section.evaluated_symbols;
  if (finite(symbolCount)) sampleBits.push(`${fmtNum(symbolCount, 0)} symbols`);
  if (sample?.sessions != null) sampleBits.push(`${sessionsLabel(sample.sessions)} sessions per symbol`);
  if (finite(sample?.bars_fetched)) sampleBits.push(`${fmtNum(sample.bars_fetched, 0)} real 5m bars`);
  if (sampleBits.length > 0) lines.push(`Sample: ${sampleBits.join(', ')}.`);
  if (finite(section.combinations_tested)) {
    lines.push(`Combinations tested: ${fmtNum(section.combinations_tested, 0)}.`);
  }
  if (section.message) lines.push(section.message);
  lines.push('Cost drag is in percentage points (pp).');
  return { intent: 'intraday', grounded: true, text: lines.join('\n'), followUps: FOLLOW_UPS.intraday };
}

function timeAnswer(payload: LearningSummaryResponse): LearningAssistantAnswer {
  const profile = payload.pipeline_profile || payload.where_time_goes;
  const rows = orderedStages(profile);
  if (!isReady(profile) || rows.length === 0) {
    return missingAnswer('time', 'The pipeline timing profile', FOLLOW_UPS.time);
  }
  const lines: string[] = [];
  if (profile?.takeaway) lines.push(profile.takeaway);
  let slowest: LearningTimingStage | null = null;
  for (const stage of rows) {
    if (finite(stage.wall_time_seconds) && (!slowest || (slowest.wall_time_seconds ?? -1) < stage.wall_time_seconds)) {
      slowest = stage;
    }
    const bits = [`${stage.label || stage.key}: ${seconds(stage.wall_time_seconds)}`];
    if (stage.status) bits.push(stage.status);
    if (finite(stage.calls)) bits.push(`${fmtNum(stage.calls, 0)} calls`);
    lines.push(bits.join(' · '));
  }
  if (slowest) {
    lines.push(`Biggest time sink: ${slowest.label || slowest.key} at ${seconds(slowest.wall_time_seconds)}.`);
  }
  if (finite(profile?.total_wall_time_seconds)) {
    lines.push(`Total wall time: ${seconds(profile.total_wall_time_seconds)}.`);
  }
  lines.push('Timings vary by machine and load; they are engineering diagnostics, not market results.');
  return { intent: 'time', grounded: true, text: lines.join('\n'), followUps: FOLLOW_UPS.time };
}

function scaleAnswer(payload: LearningSummaryResponse): LearningAssistantAnswer {
  const section = payload.scale_benchmark;
  const { rows, keys } = scaleView(payload);
  if (!isReady(section) || rows.length === 0 || keys.length === 0) {
    return missingAnswer('scale', 'The scale benchmark', FOLLOW_UPS.scale);
  }
  const lines: string[] = [];
  if (section.takeaway) lines.push(section.takeaway);
  if (section.synthetic === true) {
    lines.push(
      `Synthetic experiment only: ${
        section.warning || 'rows are synthetic; timings measure implementation cost, not market results.'
      }`,
    );
  }
  const feature = section.feature;
  if (feature && feature.name != null) {
    const featureBits = [String(feature.name)];
    if (feature.formula != null) featureBits.push(String(feature.formula));
    else if (feature.window != null) featureBits.push(`window ${String(feature.window)}`);
    lines.push(`Feature benchmarked: ${featureBits.join(' — ')}.`);
  }
  const sorted = [...rows].sort((a, b) => a.rows - b.rows);
  for (const row of sorted) {
    const timings = keys
      .map((method) => `${SCALE_METHOD_LABELS[method] || method.replace(/_/g, ' ')} ${seconds(row.timings_seconds?.[method])}`)
      .join(', ');
    lines.push(`${rowsLabel(row.rows)} rows: ${timings}.`);
  }
  if (rows.some((row) => typeof row.verified_equal === 'boolean')) {
    const allEqual = rows.every((row) => row.verified_equal !== false);
    lines.push(
      allEqual
        ? 'Feature outputs verified equal across methods: yes.'
        : 'Feature outputs verified equal across methods: no — a mismatch is flagged.',
    );
  }
  return { intent: 'scale', grounded: true, text: lines.join('\n'), followUps: FOLLOW_UPS.scale };
}

function frozenAnswer(payload: LearningSummaryResponse): LearningAssistantAnswer {
  const section = payload.frozen_forward_test;
  if (!hasFrozen(payload)) {
    return missingAnswer('frozen', 'The frozen forward test', FOLLOW_UPS.frozen);
  }
  const lines: string[] = [];
  if (section.takeaway) lines.push(section.takeaway);
  lines.push(`Status: ${section.status_label}.`);
  const ruleBits: string[] = [];
  if (section.evaluation_rule) ruleBits.push(section.evaluation_rule);
  if (finite(section.horizon_days)) ruleBits.push(`horizon ${section.horizon_days} trading sessions`);
  if (finite(section.transaction_cost_pct)) {
    ruleBits.push(`${section.transaction_cost_pct}% cost per active trade`);
  }
  if (ruleBits.length > 0) lines.push(`Rule: ${ruleBits.join(' · ')}.`);
  if (finite(section.models_frozen)) lines.push(`Frozen models: ${fmtNum(section.models_frozen, 0)}.`);
  const evaluated = section.evaluated_symbols ?? [];
  const awaiting = section.awaiting_symbols ?? [];
  if (evaluated.length > 0) {
    const shown = evaluated.slice(0, 6);
    for (const row of shown) {
      const bits: string[] = [];
      if (row.model) bits.push(row.model);
      if (finite(row.oos_accuracy)) bits.push(`OOS accuracy ${pct(row.oos_accuracy)}`);
      if (finite(row.net_return_pct)) bits.push(`net return ${signedPct(row.net_return_pct)}`);
      if (finite(row.predictions)) bits.push(`${fmtNum(row.predictions, 0)} predictions`);
      lines.push(`${row.symbol}: ${bits.join(', ') || 'no stats recorded'}.`);
    }
    if (evaluated.length > shown.length) {
      lines.push(`…and ${evaluated.length - shown.length} more evaluated symbols.`);
    }
  } else {
    lines.push(
      `No realized post-freeze outcomes yet${
        awaiting.length > 0 ? `; ${plural(awaiting.length, 'symbol')} awaiting data after the freeze date` : ''
      }. Pre-freeze rows are never counted as forward results.`,
    );
  }
  const paper = section.paper;
  if (paper) {
    if (paper.available === false) {
      lines.push(`Paper result vs Nifty: not generated yet${paper.detail ? ` — ${paper.detail}` : ''}.`);
    } else {
      const tracks: Array<[string, LearningFrozenPaperTrack | undefined]> = [
        ['Nifty benchmark', paper.benchmark ?? paper.tracks?.index],
        ['Paper portfolio', paper.picks ?? paper.tracks?.picks],
      ];
      for (const [label, track] of tracks) {
        if (!track) continue;
        const bits = [`return ${signedPct(track.return_pct)}`];
        if (finite(track.current_value) && finite(track.invested)) {
          bits.push(
            `₹${fmtNum(track.current_value, 2, '—')} current value on ₹${fmtNum(track.invested, 2, '—')} invested`,
          );
        } else if (finite(track.current_value)) {
          bits.push(`current value ₹${fmtNum(track.current_value, 2, '—')}`);
        }
        lines.push(`${track.label || label}: ${bits.join(', ')}.`);
      }
      if (paper.summary_line) lines.push(paper.summary_line);
      if (paper.as_of_date) {
        lines.push(
          `As of ${paper.as_of_date}${
            paper.benchmark_symbol ? ` · benchmark proxy ${paper.benchmark_symbol}` : ''
          }.`,
        );
      }
    }
  }
  return { intent: 'frozen', grounded: true, text: lines.join('\n'), followUps: FOLLOW_UPS.frozen };
}

function limitsAnswer(payload: LearningSummaryResponse): LearningAssistantAnswer {
  const section = payload.limits;
  if (!isReady(section)) return missingAnswer('limits', 'The limits section', FOLLOW_UPS.limits);
  const lines: string[] = [];
  if (section.takeaway) lines.push(section.takeaway);
  const bias = section.survivorship_bias_warning || section.survivorship_warning;
  if (bias) lines.push(`Survivorship bias: ${bias}`);
  const sample = section.small_intraday_sample;
  if (isReady(sample)) {
    const bits: string[] = [];
    if (finite(sample?.symbols)) bits.push(`${fmtNum(sample.symbols, 0)} symbols`);
    if (sample?.sessions != null) bits.push(`${sessionsLabel(sample.sessions)} sessions per symbol`);
    if (finite(sample?.bars_fetched)) bits.push(`${fmtNum(sample.bars_fetched, 0)} bars`);
    if (bits.length > 0) lines.push(`Small intraday sample: ${bits.join(', ')}.`);
    if (sample?.takeaway) lines.push(sample.takeaway);
  } else {
    lines.push('Small intraday sample: not generated yet.');
  }
  const yahoo = section.yahoo_source;
  if (isReady(yahoo)) {
    const name = String(yahoo?.name || 'Yahoo').replace(/^./, (c) => c.toUpperCase());
    lines.push(
      `Unofficial data source: ${name} is unofficial. ${yahoo?.note || 'Bars can be delayed, limited, incomplete or revised.'}${
        yahoo?.limit_note ? ` ${yahoo.limit_note}` : ''
      }`,
    );
  } else {
    lines.push('Unofficial data source: not generated yet.');
  }
  const explainNote = section.explainability;
  const explainability = payload.explainability;
  if (isReady(explainNote)) {
    lines.push(
      `Explainability: ${
        explainNote?.importance_is_not_causation ||
        explainability?.importance_is_not_causation ||
        'Feature importance describes this fitted model on one held-out fold; it is not a causal claim.'
      }`,
    );
    const chosen = explainability?.chosen_model || explainability?.best_model || explainNote?.chosen_model;
    const topFeature = chosen ? explainability?.models?.[chosen]?.feature_importances?.[0] : undefined;
    const detail: string[] = [];
    if (chosen) detail.push(`model ${chosen}`);
    if (topFeature) {
      detail.push(
        `top feature ${topFeature.feature} (${fmtNum(topFeature.importance_mean * 100, 2, '—')} pp accuracy drop)`,
      );
    }
    if (explainNote?.symbol) detail.unshift(`symbol ${explainNote.symbol}`);
    if (detail.length > 0) lines.push(`Model detail: ${detail.join(' · ')}.`);
  } else {
    lines.push('Explainability note: not generated yet.');
  }
  if (lines.length === 1) lines.push('No separate caveats are recorded in this limits section.');
  return { intent: 'limits', grounded: true, text: lines.join('\n'), followUps: FOLLOW_UPS.limits };
}

function changeMindAnswer(payload: LearningSummaryResponse): LearningAssistantAnswer {
  const items =
    payload.what_would_change_my_mind && payload.what_would_change_my_mind.length > 0
      ? payload.what_would_change_my_mind
      : FALLBACK_CHANGE_MIND;
  const lead =
    items.length === 3
      ? 'Treat an ML edge as real only when all three are true:'
      : `Treat an ML edge as real only when all ${items.length} of these are true:`;
  const lines = [lead, ...items.map((item, index) => `${index + 1}. ${item}`)];
  return { intent: 'change_mind', grounded: true, text: lines.join('\n'), followUps: FOLLOW_UPS.change_mind };
}

function overviewAnswer(payload: LearningSummaryResponse): LearningAssistantAnswer {
  const profile = payload.pipeline_profile || payload.where_time_goes;
  const sections: Array<{ label: string; ready: boolean; takeaway?: string }> = [
    { label: 'Daily ML', ready: hasDaily(payload), takeaway: payload.daily_ml?.takeaway },
    { label: 'Leakage demo', ready: hasLeakage(payload), takeaway: payload.leakage_demo?.takeaway },
    { label: 'Intraday', ready: hasIntraday(payload), takeaway: payload.intraday?.takeaway },
    { label: 'Where the time goes', ready: hasTime(payload), takeaway: profile?.takeaway },
    { label: 'Scale benchmark', ready: hasScale(payload), takeaway: payload.scale_benchmark?.takeaway },
    { label: 'Frozen forward test', ready: hasFrozen(payload), takeaway: payload.frozen_forward_test?.takeaway },
    { label: 'Limits', ready: hasLimits(payload), takeaway: payload.limits?.takeaway },
  ];
  const readyCount = sections.filter((section) => section.ready).length;
  const lines = [
    readyCount === 0
      ? 'None of the research sections are generated yet, so there is no summary to spin:'
      : 'Here is the saved learning summary in one breath:',
    ...sections.map(
      (section) =>
        `• ${section.label}: ${
          section.ready ? section.takeaway || 'available in the saved payload.' : 'not generated yet.'
        }`,
    ),
  ];
  return { intent: 'overview', grounded: true, text: lines.join('\n'), followUps: FOLLOW_UPS.overview };
}

function demoAnswer(payload: LearningSummaryResponse): LearningAssistantAnswer {
  const sectionDemos = [
    payload.daily_ml,
    payload.leakage_demo,
    payload.intraday,
    payload.scale_benchmark,
    payload.frozen_forward_test,
    payload.limits,
  ].some((section) => section?.demo === true);
  const demo = payload.demo === true || sectionDemos;
  const lines: string[] = [];
  if (demo) {
    lines.push(
      'Yes — this payload is flagged DEMO, so the values are synthetic fixtures, not real analysis or market results.',
    );
    if (payload.data_policy) lines.push(payload.data_policy);
  } else {
    lines.push('No — this payload is not flagged as demo.');
    if (payload.data_policy) lines.push(payload.data_policy);
    else lines.push('It is built from saved research artifacts, with no live refetch by this page.');
  }
  return { intent: 'demo', grounded: true, text: lines.join('\n'), followUps: FOLLOW_UPS.demo };
}

function resolveIntent(payload: LearningSummaryResponse, intent: LearningIntent): LearningAssistantAnswer {
  switch (intent) {
    case 'daily_ml':
      return dailyMLAnswer(payload);
    case 'leakage':
      return leakageAnswer(payload);
    case 'intraday':
      return intradayAnswer(payload);
    case 'time':
      return timeAnswer(payload);
    case 'scale':
      return scaleAnswer(payload);
    case 'frozen':
      return frozenAnswer(payload);
    case 'limits':
      return limitsAnswer(payload);
    case 'change_mind':
      return changeMindAnswer(payload);
    case 'overview':
      return overviewAnswer(payload);
    case 'demo':
      return demoAnswer(payload);
    case 'advice':
      return adviceAnswer(payload);
    case 'greeting':
      return greetingAnswer();
    case 'thanks':
      return thanksAnswer();
    case 'fallback':
    default:
      return fallbackAnswer();
  }
}

function withDemoPrefix(payload: LearningSummaryResponse, answer: LearningAssistantAnswer): LearningAssistantAnswer {
  if (payload.demo !== true) return answer;
  return {
    ...answer,
    text: `DEMO fixture — synthetic values only, not real results.\n${answer.text}`,
  };
}

/** Main entry point used by the chat UI and unit tests. Synchronous and local. */
export function answerLearningQuestion(
  payload: LearningSummaryResponse,
  question: string,
): LearningAssistantAnswer {
  const q = normalizeQuestion(question);
  if (!q) {
    return withDemoPrefix(payload, {
      intent: 'fallback',
      grounded: false,
      text: "Drop a question about the saved learning summary and I'll check the receipts. I only answer from this page's payload and never guess.",
      followUps: FOLLOW_UPS.fallback,
    });
  }
  const intent = detectIntent(q);
  return withDemoPrefix(payload, resolveIntent(payload, intent));
}

/** First assistant message shown in the chat log. */
export function buildLearningWelcome(payload: LearningSummaryResponse): string {
  return withDemoPrefix(payload, greetingAnswer()).text;
}

/* ---------- Gen-Z vibe check (payload-derived, no invented numbers) ---------- */

export function buildLearningVibe(payload: LearningSummaryResponse): LearningVibe {
  const daily = payload.daily_ml;
  const corrected = daily?.corrected_passing_count;
  const raw = daily?.raw_passing_count;
  const combos = daily?.combinations_tested;

  let correctionStat = 'not generated yet';
  if (hasDaily(payload)) {
    if (finite(corrected) && finite(combos)) correctionStat = `${fmtNum(corrected, 0)}/${fmtNum(combos, 0)} still standing`;
    else if (finite(corrected)) correctionStat = `${fmtNum(corrected, 0)} still standing`;
    else correctionStat = 'counts not recorded';
  }

  let leakageStat = 'not generated yet';
  if (hasLeakage(payload)) {
    const results = payload.leakage_demo.results ?? {};
    const honest =
      results.honest_walk_forward?.accuracy ?? payload.leakage_demo.honest_accuracy ?? null;
    const leakyValues = Object.entries(results)
      .filter(([key]) => key !== 'honest_walk_forward')
      .map(([, row]) => row.accuracy)
      .filter((value): value is number => finite(value));
    const maxLeaky = leakyValues.length > 0 ? Math.max(...leakyValues) : null;
    if (finite(honest) && finite(maxLeaky)) leakageStat = `honest ${pct(honest)} vs leaky ${pct(maxLeaky)}`;
    else if (finite(honest)) leakageStat = `honest ${pct(honest)}`;
    else leakageStat = 'results available';
  }

  let costStat = 'not generated yet';
  if (hasIntraday(payload)) {
    const nets = Object.values(payload.intraday.by_model ?? {})
      .map((row) => row.net_return_pct ?? row.mean_return_pct)
      .filter((value): value is number => finite(value));
    if (nets.length > 0) {
      const best = Math.max(...nets);
      costStat = nets.every((value) => value < 0)
        ? `all red · best ${signedPct(best)}`
        : `best net ${signedPct(best)}`;
    } else {
      costStat = 'net returns not recorded';
    }
  }

  let frozenStat = 'not generated yet';
  if (hasFrozen(payload)) frozenStat = payload.frozen_forward_test.status_label || 'status recorded';

  const stats: LearningVibeStat[] = [
    { label: 'correction check', value: correctionStat },
    { label: 'reality check', value: leakageStat },
    { label: 'after costs', value: costStat },
    { label: 'frozen watch', value: frozenStat },
  ];

  const anyReady =
    hasDaily(payload) ||
    hasLeakage(payload) ||
    hasIntraday(payload) ||
    hasTime(payload) ||
    hasScale(payload) ||
    hasFrozen(payload) ||
    hasLimits(payload);

  let headline: string;
  let subline: string;
  let emoji: string;
  if (!anyReady) {
    emoji = '👀';
    headline = 'The research is still cooking';
    subline =
      'No research artifacts are saved yet, so there is no hot take to give. Empty states stay honest — run the research scripts and refresh.';
  } else if (payload.demo === true) {
    emoji = '🧪';
    headline = 'Demo tea, clearly labeled';
    subline =
      'Flagged DEMO fixture: every number here is synthetic, not real analysis or market results. The vibe is still educational — check the correction and limits before believing any raw pass.';
  } else if (finite(corrected) && corrected === 0) {
    emoji = '🧊';
    const rawBit = finite(raw) ? `${fmtNum(raw, 0)} raw pass${raw === 1 ? '' : 'es'} → ` : '';
    subline = `${rawBit}${fmtNum(corrected, 0)} corrected. Raw passes have main-character energy, but correction said be serious — treat them as chance until a frozen forward test says otherwise.`;
    headline = 'No cap: nothing cleared correction yet';
  } else if (finite(corrected) && corrected > 0) {
    emoji = '✨';
    headline = `${fmtNum(corrected, 0)} ${corrected === 1 ? 'combination' : 'combinations'} survived correction`;
    subline =
      'That clears the first filter, not the whole vibe check. Leakage, costs, frozen forward data and limits still get a vote before anyone trusts the edge.';
  } else if (hasDaily(payload)) {
    emoji = '🎧';
    headline = 'Raw passes are loud; correction is the filter';
    subline = 'The saved comparison is available, but it does not record a corrected count yet. No victory lap until the correction number shows up.';
  } else {
    emoji = '✨';
    headline = 'Saved artifacts, zero hype';
    subline =
      'Some sections are still empty, so this is a partial recap from only the saved payload. No invented numbers and no live refetch.';
  }

  return { headline, subline, emoji, stats };
}
