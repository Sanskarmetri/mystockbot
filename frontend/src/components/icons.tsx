/** Minimal inline stroke-icon set. No dependency, consistent 1.5px strokes. */
import type { ReactNode, SVGProps } from 'react';

function base(props: SVGProps<SVGSVGElement>, children: ReactNode) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
      width={18}
      height={18}
      {...props}
    >
      {children}
    </svg>
  );
}

export const Icon = {
  grid: (p: SVGProps<SVGSVGElement>) =>
    base(p, (<>
      <rect x="3.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="3.5" y="13.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="13.5" width="7" height="7" rx="1.5" />
    </>)),
  candle: (p: SVGProps<SVGSVGElement>) =>
    base(p, (<>
      <path d="M7 4v3M7 14v3M5 7h4v7H5z" />
      <path d="M17 7v2M17 15v2M15 9h4v6h-4z" />
      <path d="M3 20h18" />
    </>)),
  star: (p: SVGProps<SVGSVGElement>) =>
    base(p, (<path d="M12 4l2.3 4.9 5.2.6-3.9 3.6 1 5.2-4.6-2.6-4.6 2.6 1-5.2L4.5 9.5l5.2-.6z" />)),
  spark: (p: SVGProps<SVGSVGElement>) =>
    base(p, (<>
      <path d="M12 3v5M12 16v5M3 12h5M16 12h5" />
      <circle cx="12" cy="12" r="2.2" />
    </>)),
  sliders: (p: SVGProps<SVGSVGElement>) =>
    base(p, (<>
      <path d="M5 7h9M18 7h1M5 17h3M12 17h7" />
      <circle cx="16" cy="7" r="2" />
      <circle cx="10" cy="17" r="2" />
    </>)),
  clock: (p: SVGProps<SVGSVGElement>) =>
    base(p, (<>
      <circle cx="12" cy="12" r="8" />
      <path d="M12 8v4l2.8 1.6" />
    </>)),
  gear: (p: SVGProps<SVGSVGElement>) =>
    base(p, (<>
      <circle cx="12" cy="12" r="3" />
      <path d="M12 2.8v3M12 18.2v3M2.8 12h3M18.2 12h3M5.5 5.5l2.1 2.1M16.4 16.4l2.1 2.1M18.5 5.5l-2.1 2.1M7.6 16.4l-2.1 2.1" />
    </>)),
  search: (p: SVGProps<SVGSVGElement>) =>
    base(p, (<>
      <circle cx="11" cy="11" r="6.5" />
      <path d="M16 16l5 5" />
    </>)),
  refresh: (p: SVGProps<SVGSVGElement>) =>
    base(p, (<>
      <path d="M20 12a8 8 0 1 1-2.5-5.8" />
      <path d="M20 3.5V8h-4.5" />
    </>)),
  chevron: (p: SVGProps<SVGSVGElement>) => base(p, <path d="M9 5l7 7-7 7" />),
  plus: (p: SVGProps<SVGSVGElement>) => base(p, (<><path d="M12 5v14M5 12h14" /></>)),
  alert: (p: SVGProps<SVGSVGElement>) =>
    base(p, (<>
      <path d="M12 4L2.8 19.5h18.4z" />
      <path d="M12 10v4M12 17.2v.3" />
    </>)),
  check: (p: SVGProps<SVGSVGElement>) => base(p, <path d="M4.5 12.5l5 5L19.5 7" />),
  cross: (p: SVGProps<SVGSVGElement>) => base(p, (<><path d="M6 6l12 12M18 6L6 18" /></>)),
  dot: (p: SVGProps<SVGSVGElement>) =>
    base(p, <circle cx="12" cy="12" r="4" fill="currentColor" stroke="none" />),
  scale: (p: SVGProps<SVGSVGElement>) =>
    base(p, (<>
      <path d="M12 4v16M7.5 20h9M4 8h16" />
      <path d="M7 8l-3 6a3 3 0 0 0 6 0zM17 8l-3 6a3 3 0 0 0 6 0z" />
    </>)),
  book: (p: SVGProps<SVGSVGElement>) =>
    base(p, (<>
      <path d="M4.5 5.5A2.5 2.5 0 0 1 7 3h12.5v16H7a2.5 2.5 0 0 0-2.5 2.5z" />
      <path d="M4.5 5.5v16" />
      <path d="M8.5 7.5h7M8.5 11h7" />
    </>)),
};

export type IconName = keyof typeof Icon;
