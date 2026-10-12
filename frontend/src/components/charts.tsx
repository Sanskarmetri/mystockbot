/** Lightweight-charts wrappers (v4 API). Nulls are dropped — never interpolated. */
import { useEffect, useRef } from 'react';
import {
  ColorType,
  createChart,
  LineStyle,
  type IChartApi,
} from 'lightweight-charts';

const TEXT = '#94a3b8';
const GRID = 'rgba(148, 163, 184, 0.08)';

function baseChart(el: HTMLElement, height: number): IChartApi {
  return createChart(el, {
    width: el.clientWidth,
    height,
    layout: { background: { type: ColorType.Solid, color: 'transparent' }, textColor: TEXT },
    grid: { vertLines: { color: GRID }, horzLines: { color: GRID } },
    timeScale: { borderColor: GRID },
    rightPriceScale: { borderColor: GRID },
  });
}

function useResponsive(chartRef: React.MutableRefObject<IChartApi | null>, elRef: React.RefObject<HTMLDivElement>) {
  useEffect(() => {
    const el = elRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => {
      chartRef.current?.applyOptions({ width: el.clientWidth });
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [chartRef, elRef]);
}

function dayOf(iso: string): string {
  return iso.slice(0, 10);
}

export interface Ohlc {
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
}

export function PriceChart({ bars, smaShort, smaLong, labelShort, labelLong }: {
  bars: Ohlc[];
  smaShort: (number | null)[];
  smaLong: (number | null)[];
  labelShort: string;
  labelLong: string;
}) {
  const elRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  useResponsive(chartRef, elRef);
  useEffect(() => {
    const el = elRef.current;
    if (!el) return;
    el.innerHTML = '';
    const chart = baseChart(el, 340);
    chartRef.current = chart;
    chart.addCandlestickSeries({
      upColor: '#10b981', downColor: '#f43f5e',
      wickUpColor: '#10b981', wickDownColor: '#f43f5e', borderVisible: false,
    }).setData(bars.map((b) => ({
      time: dayOf(b.timestamp), open: b.open, high: b.high, low: b.low, close: b.close,
    })));
    const line = (values: (number | null)[], color: string, title: string) => {
      const pts = values
        .map((v, i) => ({ v, t: bars[i] && dayOf(bars[i].timestamp) }))
        .filter((p) => p.v !== null && p.t)
        .map((p) => ({ time: p.t as string, value: p.v as number }));
      if (pts.length) chart.addLineSeries({ color, lineWidth: 2, title }).setData(pts);
    };
    line(smaShort, '#a78bfa', labelShort);
    line(smaLong, '#38bdf8', labelLong);
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [bars, smaShort, smaLong, labelShort, labelLong]);
  return <div ref={elRef} className="w-full" role="img" aria-label="Price chart with moving averages" />;
}

export function RsiChart({ timestamps, values }: { timestamps: string[]; values: (number | null)[] }) {
  const elRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  useResponsive(chartRef, elRef);
  useEffect(() => {
    const el = elRef.current;
    if (!el) return;
    el.innerHTML = '';
    const chart = baseChart(el, 200);
    chartRef.current = chart;
    const pts = values
      .map((v, i) => ({ v, t: timestamps[i] && dayOf(timestamps[i]) }))
      .filter((p) => p.v !== null && p.t)
      .map((p) => ({ time: p.t as string, value: p.v as number }));
    chart.addLineSeries({ color: '#c084fc', lineWidth: 2, title: 'RSI' }).setData(pts);
    for (const level of [70, 30]) {
      chart.addLineSeries({
        color: 'rgba(148,163,184,0.5)', lineWidth: 1, lineStyle: LineStyle.Dashed,
        priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
      }).setData(pts.map((p) => ({ time: p.time, value: level })));
    }
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [timestamps, values]);
  return <div ref={elRef} className="w-full" role="img" aria-label="RSI chart" />;
}

export function MacdChart({ timestamps, macd, signal, hist }: {
  timestamps: string[]; macd: (number | null)[]; signal: (number | null)[]; hist: (number | null)[];
}) {
  const elRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  useResponsive(chartRef, elRef);
  useEffect(() => {
    const el = elRef.current;
    if (!el) return;
    el.innerHTML = '';
    const chart = baseChart(el, 220);
    chartRef.current = chart;
    const toPts = (values: (number | null)[]) =>
      values
        .map((v, i) => ({ v, t: timestamps[i] && dayOf(timestamps[i]) }))
        .filter((p) => p.v !== null && p.t)
        .map((p) => ({ time: p.t as string, value: p.v as number }));
    chart.addLineSeries({ color: '#38bdf8', lineWidth: 2, title: 'MACD' }).setData(toPts(macd));
    chart.addLineSeries({ color: '#f472b6', lineWidth: 2, title: 'Signal' }).setData(toPts(signal));
    const h = toPts(hist).map((p) => ({
      ...p,
      color: p.value >= 0 ? 'rgba(16,185,129,0.5)' : 'rgba(244,63,94,0.5)',
    }));
    if (h.length) chart.addHistogramSeries({}).setData(h);
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [timestamps, macd, signal, hist]);
  return <div ref={elRef} className="w-full" role="img" aria-label="MACD chart" />;
}

export function VolumeChart({ timestamps, volume, avg, avgLabel }: {
  timestamps: string[]; volume: (number | null)[]; avg: (number | null)[]; avgLabel: string;
}) {
  const elRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  useResponsive(chartRef, elRef);
  useEffect(() => {
    const el = elRef.current;
    if (!el) return;
    el.innerHTML = '';
    const chart = baseChart(el, 180);
    chartRef.current = chart;
    const vols = volume
      .map((v, i) => ({ v, t: timestamps[i] && dayOf(timestamps[i]) }))
      .filter((p) => p.v !== null && p.t)
      .map((p) => ({ time: p.t as string, value: p.v as number, color: 'rgba(148,163,184,0.45)' }));
    if (vols.length) chart.addHistogramSeries({}).setData(vols);
    const a = avg
      .map((v, i) => ({ v, t: timestamps[i] && dayOf(timestamps[i]) }))
      .filter((p) => p.v !== null && p.t)
      .map((p) => ({ time: p.t as string, value: p.v as number }));
    if (a.length) chart.addLineSeries({ color: '#fbbf24', lineWidth: 2, title: avgLabel }).setData(a);
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [timestamps, volume, avg, avgLabel]);
  return <div ref={elRef} className="w-full" role="img" aria-label="Volume chart" />;
}
