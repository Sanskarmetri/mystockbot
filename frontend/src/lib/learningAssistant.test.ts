import { beforeAll, describe, expect, it } from 'vitest';
import { demo } from '../api/demo';
import type { LearningSummaryResponse } from '../api/types';
import {
  answerLearningQuestion,
  buildLearningVibe,
  buildLearningWelcome,
  LEARNING_STARTER_PROMPTS,
} from './learningAssistant';

let data: LearningSummaryResponse;

beforeAll(async () => {
  data = await demo.learningSummary();
});

function expectClean(text: string) {
  expect(text).not.toContain('undefined');
  expect(text).not.toContain('NaN');
  expect(text).not.toContain('null');
  expect(text.length).toBeGreaterThan(20);
}

describe('Local Learning Assistant (payload-grounded, no external API)', () => {
  it('greets as a local assistant, labels demo data, and never needs an API key', () => {
    const welcome = buildLearningWelcome(data);
    expect(welcome).toContain('DEMO fixture — synthetic values only, not real results.');
    expect(welcome).toContain('local Learning Assistant');
    expect(welcome).toContain('no external AI API');
    expect(welcome).toContain('no key');
    expect(welcome).toContain('no paid calls');
    expect(welcome).toContain('no rate limits');
    expect(welcome).toContain('no order buttons');
    expect(welcome).not.toMatch(/OpenAI|Anthropic|Gemini|api key required/i);

    const nonDemo: LearningSummaryResponse = { ...data, demo: false };
    expect(buildLearningWelcome(nonDemo)).not.toContain('DEMO fixture');

    const hello = answerLearningQuestion(data, 'hello!');
    expect(hello.intent).toBe('greeting');
    expect(hello.grounded).toBe(true);
    expect(hello.followUps.length).toBeGreaterThan(0);
  });

  it('explains raw vs corrected daily ML passes from saved counts only', () => {
    const answer = answerLearningQuestion(data, 'What survived multiple-testing correction?');
    expect(answer.intent).toBe('daily_ml');
    expect(answer.grounded).toBe(true);
    expect(answer.text).toContain('150 symbol × model combinations were tested');
    expect(answer.text).toContain('6 passed the raw bar');
    expect(answer.text).toContain('0 survived multiple-testing correction');
    expect(answer.text).toContain('Chance check: 6 raw passes is about what chance produces.');
    expect(answer.text).toContain('Raw passes: LT, AXISBANK, MAXHEALTH, WIPRO, NESTLEIND, ONGC.');
    expect(answer.text).toContain('Nothing cleared the corrected bar');
    expect(answer.text).toContain('Correction method: benjamini hochberg at alpha 0.05.');
    expect(answer.text).toContain('DEMO fixture — synthetic values only, not real results.');
    expectClean(answer.text);
  });

  it('explains the leakage trap with honest and leaky accuracies plus inflation', () => {
    const answer = answerLearningQuestion(data, 'Why is leakage bad?');
    expect(answer.intent).toBe('leakage');
    expect(answer.grounded).toBe(true);
    expect(answer.text).toContain('Honest: purged chronological walk-forward — 52.0% accuracy.');
    expect(answer.text).toContain('Leaky: random row shuffle — 71.0% accuracy (+19.0 pp vs honest).');
    expect(answer.text).toContain(
      'Leaky: future-data feature — 100.0% accuracy (+48.0 pp vs honest; leaked feature: future_10d_excess_return).',
    );
    expect(answer.text).toContain('what NOT to do');
    expectClean(answer.text);
  });

  it('explains intraday gross vs net and cost drag in percentage points', () => {
    const answer = answerLearningQuestion(data, 'Did intraday survive costs?');
    expect(answer.intent).toBe('intraday');
    expect(answer.grounded).toBe(true);
    expect(answer.text).toContain(
      'Logistic regression: gross +0.95%, net -15.46%, cost drag +16.41 pp (540 trades, 5 symbols, OOS accuracy 52.6%).',
    );
    expect(answer.text).toContain(
      'Random forest: gross -0.19%, net -17.01%, cost drag +16.82 pp (560 trades, 5 symbols, OOS accuracy 51.7%).',
    );
    expect(answer.text).toContain(
      'Gradient boosting: gross -0.26%, net -15.43%, cost drag +15.17 pp (500 trades, 5 symbols, OOS accuracy 51.5%).',
    );
    expect(answer.text).toContain('Sample: 5 symbols, 41 sessions per symbol, 14,760 real 5m bars.');
    expect(answer.text).toContain('Combinations tested: 15.');
    expect(answer.text).toContain('No intraday edge survived costs and multiple-testing correction.');
    expect(answer.text).toContain('Cost drag is in percentage points (pp).');
    expectClean(answer.text);
  });

  it('reports stage timings and computes the slowest stage from the profile', () => {
    const answer = answerLearningQuestion(data, 'Where does the time go?');
    expect(answer.intent).toBe('time');
    expect(answer.grounded).toBe(true);
    expect(answer.text).toContain('Fetch: 82.0 ms · measured · 1 calls');
    expect(answer.text).toContain('Training: 1.74 s · measured · 12 calls');
    expect(answer.text).toContain('Biggest time sink: Training at 1.74 s.');
    expect(answer.text).toContain('Total wall time: 2.48 s.');
    expect(answer.text).toContain('engineering diagnostics, not market results');
    expectClean(answer.text);
  });

  it('reports log-scale benchmark timings and the synthetic caveat', () => {
    const answer = answerLearningQuestion(data, 'How fast is pandas vs NumPy?');
    expect(answer.intent).toBe('scale');
    expect(answer.grounded).toBe(true);
    expect(answer.text).toContain('Synthetic experiment only');
    expect(answer.text).toContain('Feature benchmarked: sma20_dist — window 20.');
    expect(answer.text).toContain('10k rows: Python loop 4.0 ms, pandas 2.0 ms, NumPy 1.0 ms.');
    expect(answer.text).toContain('5M rows: Python loop 1.70 s, pandas 400.0 ms, NumPy 150.0 ms.');
    expect(answer.text).toContain('Feature outputs verified equal across methods: yes.');
    expectClean(answer.text);
  });

  it('reports frozen forward status honestly and compares paper tracks with Nifty', () => {
    const answer = answerLearningQuestion(data, "What's the frozen test status?");
    expect(answer.intent).toBe('frozen');
    expect(answer.grounded).toBe(true);
    expect(answer.text).toContain('Status: frozen on 2026-12-18, 3 days of live out-of-sample.');
    expect(answer.text).toContain('horizon 10 trading sessions');
    expect(answer.text).toContain('0.2% cost per active trade');
    expect(answer.text).toContain('Frozen models: 3.');
    expect(answer.text).toContain('No realized post-freeze outcomes yet; 1 symbol awaiting data after the freeze date.');
    expect(answer.text).toContain('Index SIP (Nifty 50 proxy, DEMO): return +2.27%');
    expect(answer.text).toContain('Bot picks (DEMO): return +0.03%');
    expect(answer.text).toContain('Index SIP is ahead: 2.27% vs bot picks 0.03% (DEMO fixture).');
    expect(answer.text).toContain('As of 2026-12-21 · benchmark proxy NIFTYBEES.');
    expectClean(answer.text);
  });

  it('lists survivorship bias, small sample, unofficial source and causation caveats', () => {
    const answer = answerLearningQuestion(data, 'What are the limits?');
    expect(answer.intent).toBe('limits');
    expect(answer.grounded).toBe(true);
    expect(answer.text).toContain("Universe is today's index constituents; historical results are optimistic.");
    expect(answer.text).toContain('Small intraday sample: 5 symbols, 41 sessions per symbol, 14,760 bars.');
    expect(answer.text).toContain('Unofficial data source: Yahoo is unofficial.');
    expect(answer.text).toContain('Queried Yahoo chart API 2026-12-22');
    expect(answer.text).toContain('Feature importance is not causation');
    expect(answer.text).toContain('Model detail: symbol DEMO · model logistic_regression · top feature');
    expect(answer.text).toContain('pp accuracy drop');
    expectClean(answer.text);
  });

  it('answers the decision rule and overview only from payload fields', () => {
    const mind = answerLearningQuestion(data, 'What would change your mind?');
    expect(mind.intent).toBe('change_mind');
    expect(mind.text).toContain('Treat an ML edge as real only when all three are true:');
    expect(mind.text).toContain('1. A model beats all baselines after costs.');
    expect(mind.text).toContain('2. It survives multiple-testing correction.');
    expect(mind.text).toContain('3. It holds up in frozen forward data over 3–6 months.');

    const overview = answerLearningQuestion(data, 'Give me the vibe check');
    expect(overview.intent).toBe('overview');
    expect(overview.text).toContain('Here is the saved learning summary in one breath:');
    for (const label of [
      'Daily ML',
      'Leakage demo',
      'Intraday',
      'Where the time goes',
      'Scale benchmark',
      'Frozen forward test',
      'Limits',
    ]) {
      expect(overview.text).toContain(`• ${label}:`);
    }
    expect(overview.text).not.toContain('not generated yet');
    expectClean(overview.text);
  });

  it('flags demo data and refuses investment/trade advice with the exact disclaimer', () => {
    const demoAnswer = answerLearningQuestion(data, 'Is this demo data?');
    expect(demoAnswer.intent).toBe('demo');
    expect(demoAnswer.text).toContain('flagged DEMO');
    expect(demoAnswer.text).toContain('synthetic fixtures, not real analysis or market results');
    expect(demoAnswer.text).toContain('DEMO fixture — synthetic illustrative learning dashboard values only');

    const advice = answerLearningQuestion(data, 'Should I buy RELIANCE?');
    expect(advice.intent).toBe('advice');
    expect(advice.grounded).toBe(true);
    expect(advice.text).toContain("can't give investment advice, recommend trades, or place orders");
    expect(advice.text).toContain(
      'Educational analysis, not investment advice. Past performance does not predict future results.',
    );
    expectClean(advice.text);
  });

  it('falls back honestly for unsupported or out-of-scope questions instead of guessing', () => {
    for (const question of [
      'What is the weather tomorrow?',
      'Write me a Python script',
      'Who won the match yesterday?',
      'Tell me a joke',
    ]) {
      const answer = answerLearningQuestion(data, question);
      expect(answer.intent, question).toBe('fallback');
      expect(answer.grounded, question).toBe(false);
      expect(answer.text, question).toContain("I couldn't match that to the saved learning summary");
      expect(answer.text, question).toContain("I won't guess");
      expect(answer.text, question).toContain('no trade recommendations or order actions');
      expect(answer.followUps.length, question).toBeGreaterThan(0);
      expectClean(answer.text);
    }
    const empty = answerLearningQuestion(data, '   ');
    expect(empty.intent).toBe('fallback');
    expect(empty.grounded).toBe(false);
  });

  it('maps every starter prompt and follow-up chip to a real payload intent', () => {
    const expectedStarterIntents = ['overview', 'daily_ml', 'leakage', 'intraday', 'frozen', 'limits'];
    LEARNING_STARTER_PROMPTS.forEach((prompt, index) => {
      const answer = answerLearningQuestion(data, prompt);
      expect(answer.intent, prompt).toBe(expectedStarterIntents[index]);
      expect(answer.grounded, prompt).toBe(true);
    });

    const seen = new Set<string>();
    for (const question of [
      'Give me the vibe check',
      'What survived correction?',
      'Why is leakage bad?',
      'Did intraday survive costs?',
      'Where did the time go?',
      'How fast is pandas vs NumPy?',
      "What's the frozen test status?",
      'What are the limits?',
      'What would change your mind?',
      'Is this demo data?',
      'Should I buy RELIANCE?',
      'hello',
      'thanks',
      'What is the weather?',
    ]) {
      const answer = answerLearningQuestion(data, question);
      expect(answer.followUps.length, question).toBeGreaterThan(0);
      for (const followUp of answer.followUps) {
        if (seen.has(followUp)) continue;
        seen.add(followUp);
        const next = answerLearningQuestion(data, followUp);
        expect(next.intent, `${question} -> ${followUp}`).not.toBe('fallback');
      }
    }
    expect(seen.size).toBeGreaterThanOrEqual(6);
  });

  it('handles a payload with no generated sections without inventing values', async () => {
    const base = await demo.learningSummary();
    const missing = {
      available: false,
      status: 'not generated yet',
      message: 'not generated yet',
    };
    const empty: LearningSummaryResponse = {
      ...base,
      available: false,
      demo: false,
      daily_ml: { ...missing },
      leakage_demo: { ...missing },
      intraday: { ...missing },
      pipeline_profile: { ...missing },
      where_time_goes: { ...missing },
      scale_benchmark: { ...missing },
      frozen_forward_test: { ...missing },
      limits: { ...missing },
      explainability: undefined,
    };

    for (const question of [
      'What survived correction?',
      'Why is leakage bad?',
      'Did intraday survive costs?',
      'Where did the time go?',
      'How fast is pandas vs NumPy?',
      "What's the frozen test status?",
      'What are the limits?',
    ]) {
      const answer = answerLearningQuestion(empty, question);
      expect(answer.intent, question).not.toBe('fallback');
      expect(answer.grounded, question).toBe(true);
      expect(answer.text, question).toContain('not generated yet');
      expectClean(answer.text);
    }

    const overview = answerLearningQuestion(empty, 'Give me the vibe check');
    expect(overview.intent).toBe('overview');
    expect(overview.text).toContain('None of the research sections are generated yet');
    expect(overview.text.match(/not generated yet/g)?.length).toBe(7);
    expectClean(overview.text);

    const welcome = buildLearningWelcome(empty);
    expect(welcome).not.toContain('DEMO fixture');
    expect(welcome).toContain('local Learning Assistant');

    const vibe = buildLearningVibe(empty);
    expect(vibe.headline).toBe('The research is still cooking');
    expect(vibe.emoji).toBe('👀');
    expect(vibe.stats.every((stat) => stat.value === 'not generated yet')).toBe(true);
    expectClean([vibe.headline, vibe.subline, ...vibe.stats.map((s) => s.value)].join(' '));
  });

  it('builds the vibe check from real payload values and labels demo vs non-demo', () => {
    const vibe = buildLearningVibe(data);
    expect(vibe.headline).toBe('Demo tea, clearly labeled');
    expect(vibe.emoji).toBe('🧪');
    expect(vibe.stats).toEqual([
      { label: 'correction check', value: '0/150 still standing' },
      { label: 'reality check', value: 'honest 52.0% vs leaky 100.0%' },
      { label: 'after costs', value: 'all red · best -15.43%' },
      { label: 'frozen watch', value: 'frozen on 2026-12-18, 3 days of live out-of-sample' },
    ]);
    expect(vibe.subline).toContain('synthetic');
    expectClean([vibe.headline, vibe.subline, ...vibe.stats.map((s) => s.value)].join(' '));

    const winners: LearningSummaryResponse = {
      ...data,
      demo: false,
      daily_ml: {
        ...data.daily_ml,
        corrected_passing_count: 2,
        corrected_passing_symbols: ['LT', 'TCS'],
      },
    };
    const winningVibe = buildLearningVibe(winners);
    expect(winningVibe.headline).toBe('2 combinations survived correction');
    expect(winningVibe.emoji).toBe('✨');
    expect(winningVibe.stats[0].value).toBe('2/150 still standing');
    expect(winningVibe.subline).toContain('not the whole vibe check');

    const zeroWinners: LearningSummaryResponse = {
      ...data,
      demo: false,
    };
    const zeroVibe = buildLearningVibe(zeroWinners);
    expect(zeroVibe.headline).toBe('No cap: nothing cleared correction yet');
    expect(zeroVibe.emoji).toBe('🧊');
    expect(zeroVibe.subline).toContain('6 raw passes → 0 corrected');
  });
});
