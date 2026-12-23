import type {
  ButtonHTMLAttributes,
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
} from 'react';
import { Icon } from './icons';

/* ---------- buttons ---------- */
type BtnVariant = 'primary' | 'ghost' | 'danger' | 'quiet';

const BTN: Record<BtnVariant, string> = {
  primary:
    'border border-iris-500 bg-iris-500 text-ink-900 hover:bg-iris-300 active:scale-[0.98]',
  ghost:
    'border border-mist-500/80 bg-ink-850/70 text-mist-300 hover:border-mist-500 hover:bg-ink-800/70 hover:text-mist-100 active:scale-[0.98]',
  danger:
    'border border-loss-400/80 bg-loss-400/10 text-loss-300 hover:bg-loss-400/20 active:scale-[0.98]',
  quiet: 'border-transparent text-mist-500 hover:text-mist-100 hover:bg-ink-800/60',
};

export function Button({
  variant = 'ghost',
  children,
  className = '',
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: BtnVariant }) {
  return (
    <button
      className={`inline-flex items-center gap-2 rounded-[10px] px-3.5 py-2 text-sm font-medium transition-all duration-150 disabled:cursor-not-allowed disabled:opacity-50 ${BTN[variant]} ${className}`}
      {...rest}
    >
      {children}
    </button>
  );
}

/* ---------- page header ---------- */
export function PageHeader({
  eyebrow,
  title,
  lede,
  actions,
}: {
  eyebrow: string;
  title: string;
  lede?: string;
  actions?: ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-4">
      <div className="max-w-2xl">
        <p className="eyebrow">{eyebrow}</p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight text-mist-100 sm:text-4xl">
          {title}
        </h1>
        {lede && <p className="mt-2 max-w-xl text-[15px] leading-relaxed text-mist-500">{lede}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </header>
  );
}

/* ---------- section (separator-led, not boxed) ---------- */
export function Section({
  title,
  hint,
  action,
  children,
}: {
  title: string;
  hint?: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section>
      <div className="mb-3 flex items-baseline justify-between gap-3">
        <div>
          <h2 className="text-[15px] font-semibold tracking-tight text-mist-100">{title}</h2>
          {hint && <p className="mt-0.5 text-[13px] text-mist-500">{hint}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

/* ---------- metric ---------- */
export function Metric({
  label,
  value,
  sub,
  tone = 'neutral',
}: {
  label: string;
  value: string;
  sub?: string;
  tone?: 'neutral' | 'up' | 'down' | 'warn';
}) {
  const colors = {
    neutral: 'text-mist-100',
    up: 'text-profit-300',
    down: 'text-loss-300',
    warn: 'text-caution-200',
  } as const;
  return (
    <div>
      <p className="eyebrow">{label}</p>
      <p className={`figure mt-1.5 text-[26px] font-semibold leading-none tracking-tight ${colors[tone]}`}>
        {value}
      </p>
      {sub && <p className="mt-1.5 text-xs leading-relaxed text-mist-500">{sub}</p>}
    </div>
  );
}

/* ---------- loading ---------- */
export function Spinner({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="flex items-center gap-2.5 py-6 text-sm text-mist-500" role="status" aria-label={label}>
      <span className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-iris-400 border-t-transparent" />
      {label}
    </div>
  );
}

export function SkeletonRows({ rows = 4 }: { rows?: number }) {
  return (
    <div className="flex flex-col gap-2" aria-hidden>
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="skeleton h-11 w-full" style={{ opacity: 1 - i * 0.12 }} />
      ))}
    </div>
  );
}

export function SkeletonMetrics() {
  return (
    <div className="grid grid-cols-2 gap-6 xl:grid-cols-4" aria-hidden>
      {Array.from({ length: 4 }).map((_, i) => (
        <div key={i}>
          <div className="skeleton h-3 w-20" />
          <div className="skeleton mt-2 h-7 w-32" />
        </div>
      ))}
    </div>
  );
}

/* ---------- states ---------- */
export function EmptyState({
  icon = 'search',
  title,
  body,
  action,
}: {
  icon?: 'search' | 'candle' | 'star' | 'clock';
  title: string;
  body?: string;
  action?: ReactNode;
}) {
  return (
    <div className="panel flex flex-col items-center px-6 py-12 text-center">
      <span className="text-mist-600">{icon === 'search' ? <Icon.search width={26} height={26} /> : icon === 'star' ? <Icon.star width={26} height={26} /> : icon === 'clock' ? <Icon.clock width={26} height={26} /> : <Icon.candle width={26} height={26} />}</span>
      <p className="mt-4 text-lg font-semibold tracking-tight text-mist-100">{title}</p>
      {body && <p className="mt-1.5 max-w-md text-sm leading-relaxed text-mist-500">{body}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="panel border-loss-400/25 p-5" role="alert">
      <p className="flex items-center gap-2 text-sm font-semibold text-loss-300">
        <Icon.alert /> Couldn't load this section
      </p>
      <p className="mt-1.5 text-sm leading-relaxed text-mist-500">{message}</p>
      {onRetry && (
        <div className="mt-3">
          <Button variant="ghost" onClick={onRetry}>
            <Icon.refresh /> Retry
          </Button>
        </div>
      )}
    </div>
  );
}

/* ---------- data note ---------- */
export function DataNote({ children }: { children?: ReactNode }) {
  return (
    <p className="border-l-2 border-caution-300/40 pl-3 text-[13px] leading-relaxed text-mist-500">
      {children ?? 'Daily end-of-day data — not live. Figures can be stale; nothing here is a real-time quote.'}
    </p>
  );
}

/* ---------- form controls ---------- */
export function Field({ label, children, htmlFor }: { label: string; htmlFor?: string; children: ReactNode }) {
  return (
    <div>
      <label htmlFor={htmlFor} className="mb-1.5 block text-xs font-medium text-mist-500">
        {label}
      </label>
      {children}
    </div>
  );
}

const INPUT_CLS =
  'w-full rounded-[10px] border border-mist-500/80 bg-ink-900 px-3 py-2 text-sm text-mist-100 placeholder:text-mist-600 transition-colors focus:border-iris-500 disabled:opacity-50';

export function TextInput(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={`${INPUT_CLS} ${props.className ?? ''}`} />;
}

export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={`${INPUT_CLS} ${props.className ?? ''}`} />;
}

/* ---------- table ---------- */
export function TableWrap({ children }: { children: ReactNode }) {
  return <div className="panel overflow-x-auto p-1">{children}</div>;
}
