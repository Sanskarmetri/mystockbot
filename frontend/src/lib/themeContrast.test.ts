import { describe, expect, it } from 'vitest';
import css from '../index.css?raw';
import { CHART_COLORS } from './chartPalette';

type Rgb = [number, number, number];

function hexToRgb(hex: string): Rgb {
  const h = hex.replace('#', '');
  const full = h.length === 3 ? h.split('').map((c) => c + c).join('') : h;
  return [0, 2, 4].map((i) => parseInt(full.slice(i, i + 2), 16)) as Rgb;
}

function parseColor(value: string): Rgb | null {
  const trimmed = value.trim();
  if (/^#[0-9a-f]{3,8}$/i.test(trimmed)) return hexToRgb(trimmed.slice(0, 7));
  const m = trimmed.match(/^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)/i);
  if (m) return [Number(m[1]), Number(m[2]), Number(m[3])];
  return null;
}

function luminance(rgb: Rgb): number {
  const [r, g, b] = rgb.map((v) => {
    const c = v / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: Rgb, b: Rgb): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

function hsl(rgb: Rgb): { h: number; s: number; l: number } {
  const [r, g, b] = rgb.map((v) => v / 255);
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const l = (max + min) / 2;
  const d = max - min;
  if (d === 0) return { h: 0, s: 0, l };
  const s = d / (1 - Math.abs(2 * l - 1));
  let h: number;
  if (max === r) h = ((g - b) / d) % 6;
  else if (max === g) h = (b - r) / d + 2;
  else h = (r - g) / d + 4;
  h *= 60;
  if (h < 0) h += 360;
  return { h, s, l };
}

/** Black / near-black: very low relative luminance. */
function isNearBlack(rgb: Rgb): boolean {
  return luminance(rgb) < 0.03;
}

/** Low-luminance blue/navy hue (~195–255°); teal and lavender-sage sit outside it. */
function isBlueDark(rgb: Rgb): boolean {
  const { h, s } = hsl(rgb);
  return luminance(rgb) < 0.25 && s >= 0.2 && h >= 190 && h <= 255;
}

function assertAllowed(value: string, label: string) {
  const rgb = parseColor(value);
  expect(rgb, `${label} (${value}) should be a parseable colour`).not.toBeNull();
  if (!rgb) return;
  expect(isNearBlack(rgb), `${label} (${value}) must not be black or near-black`).toBe(false);
  expect(isBlueDark(rgb), `${label} (${value}) must not be dark blue/navy`).toBe(false);
}

const themeBlock = css.match(/@theme\s*\{([\s\S]*?)\n\}/)?.[1] ?? '';
const tokens: Record<string, string> = Object.fromEntries(
  [...themeBlock.matchAll(/--color-([a-z]+-\d+):\s*(#[0-9a-f]{6})\s*;/gi)].map((m) => [m[1], m[2].toLowerCase()]),
);

const token = (name: string): Rgb => {
  const value = tokens[name];
  if (!value) throw new Error(`Missing design token ${name}`);
  return hexToRgb(value);
};

describe('nature theme tokens', () => {
  it('defines the complete nature palette', () => {
    expect(Object.keys(tokens)).toEqual(
      expect.arrayContaining([
        'ink-950', 'ink-900', 'ink-850', 'ink-800', 'ink-700',
        'mist-100', 'mist-200', 'mist-300', 'mist-400', 'mist-500', 'mist-600',
        'iris-200', 'iris-300', 'iris-400', 'iris-500',
        'pulse-300', 'pulse-400',
        'profit-300', 'profit-400',
        'loss-200', 'loss-300', 'loss-400',
        'caution-200', 'caution-300',
        'lavender-100', 'lavender-200', 'lavender-400', 'lavender-600', 'lavender-700',
      ]),
    );
  });

  it('contains no black, near-black or dark blue/navy token', () => {
    for (const [name, value] of Object.entries(tokens)) {
      assertAllowed(value, `token ${name}`);
    }
  });

  it('keeps body text tokens at WCAG AA (>= 4.5:1) on every cream/sage surface', () => {
    const surfaces = ['ink-950', 'ink-900', 'ink-850', 'ink-800', 'ink-700'];
    const textTokens = [
      'mist-100', 'mist-200', 'mist-300', 'mist-400', 'mist-500', 'mist-600',
      'iris-200', 'iris-300', 'pulse-300', 'profit-300',
      'loss-200', 'loss-300', 'caution-200', 'lavender-700',
    ];
    for (const fg of textTokens) {
      for (const bg of surfaces) {
        const ratio = contrast(token(fg), token(bg));
        expect(ratio, `${fg} on ${bg} = ${ratio.toFixed(2)}:1`).toBeGreaterThanOrEqual(4.5);
      }
    }
  });

  it('keeps UI/graphic accent tokens at >= 3:1 on cream/sage and CTA text at >= 4.5:1', () => {
    const surfaces = ['ink-950', 'ink-900', 'ink-850', 'ink-800', 'ink-700'];
    const graphics = ['iris-400', 'iris-500', 'pulse-400', 'profit-400', 'loss-400', 'caution-300', 'lavender-400', 'lavender-600'];
    for (const fg of graphics) {
      for (const bg of surfaces) {
        const ratio = contrast(token(fg), token(bg));
        expect(ratio, `${fg} on ${bg} = ${ratio.toFixed(2)}:1`).toBeGreaterThanOrEqual(3);
      }
    }
    for (const bg of ['iris-300', 'iris-500', 'pulse-300']) {
      const ratio = contrast(token('ink-900'), token(bg));
      expect(ratio, `ink-900 on ${bg} = ${ratio.toFixed(2)}:1`).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('keeps raw CSS colour literals free of black, near-black and dark blue', () => {
    for (const m of css.matchAll(/#[0-9a-f]{3,8}\b|rgba?\([^)]*\)/gi)) {
      assertAllowed(m[0], 'CSS literal');
    }
  });

  it('keeps the chart palette accessible and free of black, near-black and dark blue', () => {
    const surfaces = [hexToRgb(tokens['ink-900']), hexToRgb(tokens['ink-950'])];
    for (const [name, value] of Object.entries(CHART_COLORS)) {
      for (const m of value.matchAll(/#[0-9a-f]{6}\b|rgba?\([^)]*\)/gi)) {
        assertAllowed(m[0], `chart ${name}`);
      }
      const rgb = parseColor(value);
      if (!rgb || name.startsWith('tooltip') || name === 'grid' || name === 'axis') continue;
      for (const surface of surfaces) {
        const ratio = contrast(rgb, surface);
        expect(ratio, `chart ${name} (${value}) = ${ratio.toFixed(2)}:1`).toBeGreaterThanOrEqual(3);
      }
    }
  });
});
