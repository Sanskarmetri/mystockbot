import { useEffect, useRef, useState, type FormEvent } from 'react';
import type { LearningSummaryResponse } from '../api/types';
import {
  answerLearningQuestion,
  buildLearningVibe,
  buildLearningWelcome,
  LEARNING_STARTER_PROMPTS,
} from '../lib/learningAssistant';
import { Icon } from './icons';

interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
}

/** Payload-derived "vibe check" summary shown at the top of /learning only. */
export function LearningVibeCheck({ payload }: { payload: LearningSummaryResponse }) {
  const vibe = buildLearningVibe(payload);
  return (
    <div className="panel genz-vibe" data-testid="learning-vibe-check">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="eyebrow">vibe check ✦ receipts only</p>
          <h2 className="genz-headline mt-2">{vibe.headline}</h2>
        </div>
        <span className="genz-sticker" aria-hidden>
          {vibe.emoji}
        </span>
      </div>
      <p className="genz-subline mt-2">{vibe.subline}</p>
      <div className="genz-stats mt-4">
        {vibe.stats.map((stat, index) => (
          <div key={stat.label} className="genz-stat" data-testid={`vibe-stat-${index}`}>
            <p className="genz-stat-label">{stat.label}</p>
            <p className="genz-stat-value">{stat.value}</p>
          </div>
        ))}
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <span className="genz-pill genz-pill-hot">artifact-only</span>
        <span className="genz-pill">no live refetch</span>
        <span className="genz-pill">no orders</span>
        {payload.demo && <span className="genz-pill genz-pill-warn">demo fixture</span>}
      </div>
    </div>
  );
}

/**
 * Free, browser-local Learning Assistant. It never calls fetch or any external
 * API — replies come synchronously from the LearningSummaryResponse prop.
 */
export function LearningChat({ payload }: { payload: LearningSummaryResponse }) {
  const [messages, setMessages] = useState<ChatMessage[]>(() => [
    { id: 'welcome', role: 'assistant', text: buildLearningWelcome(payload) },
  ]);
  const [followUps, setFollowUps] = useState<string[]>(() => [...LEARNING_STARTER_PROMPTS]);
  const [input, setInput] = useState('');
  const nextId = useRef(0);
  const logRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const log = logRef.current;
    // Keep the initial welcome scrolled to its top (so the demo label and greeting
    // are visible on small screens); only follow the conversation once it starts.
    if (log && messages.length > 1) log.scrollTop = log.scrollHeight;
  }, [messages.length]);

  const send = (raw: string) => {
    const question = raw.trim();
    if (!question) return;
    const answer = answerLearningQuestion(payload, question);
    setMessages((prev) => [
      ...prev,
      { id: `user-${nextId.current++}`, role: 'user', text: question },
      { id: `assistant-${nextId.current++}`, role: 'assistant', text: answer.text },
    ]);
    setFollowUps(answer.followUps);
    setInput('');
  };

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    send(input);
  };

  return (
    <div
      className="panel learning-chat"
      data-testid="learning-chat"
      aria-label="Learning Assistant, local and data-grounded"
    >
      <header className="learning-chat-head flex items-start justify-between gap-3">
        <div>
          <p className="eyebrow">local · data-grounded · zero paid APIs</p>
          <h2 className="genz-chat-title mt-1">
            Learning Assistant <span aria-hidden>✨</span>
          </h2>
          <p className="genz-chat-sub mt-1">
            Free and browser-local: I only read this page&apos;s saved learning summary payload. No
            external AI API, no key, no rate limits, no order buttons.
          </p>
        </div>
        <span className="genz-pill genz-pill-live shrink-0">
          <span className="genz-dot" aria-hidden />
          local brain online
        </span>
      </header>

      <div
        ref={logRef}
        className="learning-chat-log"
        role="log"
        aria-live="polite"
        aria-label="Learning Assistant chat messages"
        data-testid="learning-chat-log"
      >
        {messages.map((message) => (
          <div
            key={message.id}
            className={`chat-bubble ${
              message.role === 'user' ? 'chat-bubble-user' : 'chat-bubble-assistant'
            }`}
            data-role={message.role}
          >
            {message.text
              .split('\n')
              .filter((line) => line.trim().length > 0)
              .map((line, index) => (
                <p key={index}>{line}</p>
              ))}
            {message.role === 'assistant' && (
              <span className="chat-bubble-meta">
                <span className="genz-dot" aria-hidden />
                local brain · payload only
              </span>
            )}
          </div>
        ))}
      </div>

      <div className="flex flex-wrap gap-2" data-testid="learning-chat-prompts">
        {followUps.map((prompt) => (
          <button
            key={prompt}
            type="button"
            className="genz-chip"
            onClick={() => send(prompt)}
          >
            {prompt}
          </button>
        ))}
      </div>

      <form className="chat-input-row" onSubmit={onSubmit}>
        <label htmlFor="learning-chat-input" className="sr-only">
          Ask the local Learning Assistant
        </label>
        <input
          id="learning-chat-input"
          className="chat-input"
          value={input}
          onChange={(event) => setInput(event.target.value)}
          placeholder="Ask about these numbers…"
          autoComplete="off"
        />
        <button
          type="submit"
          className="genz-send"
          aria-label="Send question"
          disabled={!input.trim()}
        >
          <Icon.spark width={16} height={16} />
          <span>Ask</span>
        </button>
      </form>

      <p className="genz-chat-foot">
        Answers come only from the numbers in this page&apos;s payload — no guessing, no live data,
        no trade actions.{payload.demo ? ' Demo fixture: synthetic values only.' : ''} Not investment
        advice.
      </p>
    </div>
  );
}
