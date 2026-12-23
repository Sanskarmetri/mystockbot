import { beforeAll, describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { AppRoutes } from '../App';
import { demo } from '../api/demo';
import type { LearningSummaryResponse } from '../api/types';
import { LearningChat, LearningVibeCheck } from '../components/LearningAssistant';
import { LearningDashboardBody, LearningDashboardView, LEARNING_DISCLAIMER } from '../pages/LearningDashboard';
import { LEARNING_STARTER_PROMPTS } from './learningAssistant';

let data: LearningSummaryResponse;

beforeAll(async () => {
  data = await demo.learningSummary();
});

const MISSING = {
  available: false,
  status: 'not generated yet',
  message: 'not generated yet',
};

function allMissing(base: LearningSummaryResponse): LearningSummaryResponse {
  return {
    ...base,
    available: false,
    demo: false,
    daily_ml: { ...MISSING },
    leakage_demo: { ...MISSING },
    intraday: { ...MISSING },
    pipeline_profile: { ...MISSING },
    where_time_goes: { ...MISSING },
    scale_benchmark: { ...MISSING },
    frozen_forward_test: { ...MISSING },
    limits: { ...MISSING },
    explainability: undefined,
  };
}

describe('Learning dashboard UI: neumorphism + Gen-Z vibe + local chat', () => {
  it('renders the vibe check and local Learning Assistant inside the scoped view', () => {
    const html = renderToString(
      <LearningDashboardView data={data} error={null} loading={false} retry={() => {}} />,
    );

    expect(html).toContain('class="learning-vibe flex flex-col gap-7"');
    expect(html).toContain('data-testid="learning-hero"');
    expect(html).toContain('data-testid="learning-vibe-check"');
    expect(html).toContain('data-testid="learning-chat"');
    expect(html).toContain('data-testid="learning-vibe-check"');
    expect(html).toContain('vibe check ✦ receipts only');
    expect(html).toContain('Demo tea, clearly labeled');
    expect(html).toContain('0/150 still standing');
    expect(html).toContain('honest 52.0% vs leaky 100.0%');
    expect(html).toContain('all red · best -15.43%');
    expect(html).toContain('frozen on 2026-12-18, 3 days of live out-of-sample');

    expect(html).toContain('Learning Assistant');
    expect(html).toContain('local · data-grounded · zero paid APIs');
    expect(html).toContain('Free and browser-local');
    expect(html).toContain('No external AI API, no key, no rate limits, no order buttons');
    expect(html).toContain('local brain online');
    expect(html).toContain('DEMO fixture — synthetic values only, not real results.');
    expect(html).toContain('local brain · payload only');
    expect(html).toContain(LEARNING_DISCLAIMER);

    // neumorphic + Gen-Z hooks
    for (const hook of [
      'genz-vibe',
      'genz-headline',
      'genz-subline',
      'genz-stats',
      'genz-stat',
      'genz-pill',
      'genz-sticker',
      'learning-chat',
      'learning-chat-log',
      'chat-bubble',
      'chat-bubble-assistant',
      'genz-chip',
      'chat-input',
      'genz-send',
      'genz-dot',
      'neu-track',
      'neu-btn',
      'change-mind-box',
      'genz-note',
    ]) {
      expect(html, hook).toContain(hook);
    }

    expect(html).not.toContain('undefined');
    expect(html).not.toContain('NaN');
    expect(html).not.toContain('null');
  });

  it('renders a self-contained chat with log, starter prompts, input and no external action', () => {
    const html = renderToString(<LearningChat payload={data} />);

    expect(html).toContain('data-testid="learning-chat"');
    expect(html).toContain('role="log"');
    expect(html).toContain('aria-live="polite"');
    expect(html).toContain('aria-label="Learning Assistant chat messages"');
    expect(html).toContain('data-testid="learning-chat-log"');
    expect(html).toContain('id="learning-chat-input"');
    expect(html).toContain('for="learning-chat-input"');
    expect(html).toContain('Ask the local Learning Assistant');
    expect(html).toContain('placeholder="Ask about these numbers…"');
    expect(html).toContain('type="submit"');
    expect(html).toContain('aria-label="Send question"');
    expect(html).toContain('disabled');
    expect(html).toContain('data-testid="learning-chat-prompts"');
    expect(html).toContain('class="genz-chip"');
    expect((html.match(/class="genz-chip"/g) ?? []).length).toBe(LEARNING_STARTER_PROMPTS.length);
    for (const prompt of LEARNING_STARTER_PROMPTS) {
      const escaped = prompt.replace(/'/g, '&#x27;');
      expect(html).toContain(escaped);
    }
    expect(html).toContain('DEMO fixture — synthetic values only, not real results.');
    expect(html).toContain('Demo fixture: synthetic values only.');
    expect(html).toContain('Not investment advice.');
    expect(html).toContain('data-testid="learning-chat-prompts"');
    // No external links/forms — everything stays in the page.
    expect(html).not.toMatch(/https?:\/\//);
    expect(html).not.toContain('<form action');
  });

  it('keeps the vibe check and chat honest when every section is missing', async () => {
    const empty = allMissing(data);
    const body = renderToString(<LearningDashboardBody payload={empty} />);

    expect(body).toContain('data-testid="learning-vibe-check"');
    expect(body).toContain('The research is still cooking');
    expect(body).toContain('data-testid="learning-chat"');
    expect(body).toContain('Learning Assistant');
    expect(body).toContain('local brain online');
    expect(body).not.toContain('Demo tea, clearly labeled');
    expect(body).not.toContain('DEMO fixture — synthetic values only');
    expect(body).toContain(LEARNING_DISCLAIMER);
    expect(body.match(/not generated yet/g)?.length ?? 0).toBeGreaterThanOrEqual(11);
    expect(body).not.toContain('undefined');
    expect(body).not.toContain('NaN');

    const vibe = renderToString(<LearningVibeCheck payload={empty} />);
    expect((vibe.match(/not generated yet/g) ?? []).length).toBe(4);
    expect(vibe).not.toContain('demo fixture');
  });

  it('scopes the Learning dashboard look and chat away from other routes', () => {
    const home = renderToString(
      <MemoryRouter initialEntries={['/']}>
        <AppRoutes />
      </MemoryRouter>,
    );
    expect(home).not.toContain('learning-vibe');
    expect(home).not.toContain('genz-vibe');
    expect(home).not.toContain('learning-chat');

    const learning = renderToString(
      <MemoryRouter initialEntries={['/learning']}>
        <AppRoutes />
      </MemoryRouter>,
    );
    expect(learning).toContain('learning-vibe');
    expect(learning).toContain('Learning dashboard');
  });
});

