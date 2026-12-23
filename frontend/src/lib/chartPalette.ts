/**
 * Canvas chart palette. lightweight-charts renders to canvas, so it cannot
 * resolve CSS variables; these hex/rgba values are derived from the nature
 * design tokens in index.css and stay readable on the cream/off-white panels.
 */
export const CHART_COLORS = {
  text: '#556752',
  grid: 'rgba(94, 114, 89, 0.16)',
  axis: 'rgba(94, 114, 89, 0.34)',
  crosshair: 'rgba(44, 107, 71, 0.55)',
  crosshairLabelBg: '#2c6b47',
  priceLine: 'rgba(44, 107, 71, 0.5)',
  threshold: 'rgba(94, 114, 89, 0.5)',
  leaf: '#2c6b47',
  forest: '#3e7350',
  teal: '#2f837c',
  sunflower: '#a87618',
  terracotta: '#b8593b',
  lavender: '#6b5a8e',
  positive: '#3f8a57',
  negative: '#b8593b',
  volumeBar: 'rgba(94, 114, 89, 0.55)',
  macdPositive: 'rgba(63, 138, 87, 0.55)',
  macdNegative: 'rgba(184, 89, 59, 0.55)',
  tooltipBg: 'rgba(251, 250, 244, 0.97)',
  tooltipBorder: 'rgba(94, 114, 89, 0.34)',
  tooltipShadow: '0 8px 20px rgba(94, 114, 89, 0.18)',
  tooltipText: '#2f3e2e',
  tooltipMuted: '#556752',
  tooltipAccent: '#2c6b47',
} as const;
