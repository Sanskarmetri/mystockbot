/**
 * Lightweight-charts wrappers (v4 API). Nulls are dropped — never interpolated.
 * All colors come from the design tokens (hard-coded hex equivalents because
 * canvas cannot resolve CSS variables).
 */
import { useEffect, useRef } from 'react';
import {
  ColorType,
  createChart,
  LineStyle,
  type IChartApi,
  type ISeriesApi,
  type SeriesDataItemTypeMap,
  type UTCTimestamp,
} from 'lightweight-charts';
import { CHART_COLORS } from '../lib/chartPalette';

function baseChart(el: HTMLElement, height: number): IChartApi {
  return createChart(el, {
    width: el.clientWidth || 600,
    height,
    layout: {
      background: { type: ColorType.Solid, color: 'transparent' },
      textColor: CHART_COLORS.text,
      fontSize: 11,
    },
    grid: {
      vertLines: { color: CHART_COLORS.grid },
      horzLines: { color: CHART_COLORS.grid },
    },
    timeScale: { borderColor: CHART_COLORS.axis, rightOffset: 2 },
    rightPriceScale: { borderColor: CHART_COLORS.axis },
    crosshair: {
      vertLine: {
        color: CHART_COLORS.crosshair,
        width: 1,
        style: LineStyle.Dashed,
        labelBackgroundColor: CHART_COLORS.crosshairLabelBg,
      },
      horzLine: {
        color: CHART_COLORS.crosshair,
        width: 1,
        style: LineStyle.Dashed,
        labelBackgroundColor: CHART_COLORS.crosshairLabelBg,
      },
    },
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

function toPoints(
  values: (number | null)[],
  stamps: string[],
): { time: string; value: number }[] {
  return values
    .map((v, i) => ({ v, t: stamps[i] && dayOf(stamps[i]) }))
    .filter((p): p is { v: number; t: string } => p.v !== null && p.v !== undefined && !!p.t)
    .map((p) => ({ time: p.t, value: p.v as number }));
}

export interface Ohlc {
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
}

export function ChartLegend({ items }: { items: { label: string; color: string }[] }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-mist-500">
      {items.map((it) => (
        <span key={it.label} className="inline-flex items-center gap-1.5">
          <span className="inline-block h-0.5 w-3.5 rounded-full" style={{ background: it.color }} aria-hidden />
          {it.label}
        </span>
      ))}
    </div>
  );
}

export function PriceChart({
  bars,
  smaShort,
  smaLong,
  labelShort,
  labelLong,
  height = 360,
}: {
  bars: Ohlc[];
  smaShort: (number | null)[];
  smaLong: (number | null)[];
  labelShort: string;
  labelLong: string;
  height?: number;
}) {
  const elRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  useResponsive(chartRef, elRef);

  useEffect(() => {
    const el = elRef.current;
    if (!el) return;
    el.innerHTML = '';
    const chart = baseChart(el, height);
    chartRef.current = chart;

    const candle = chart.addCandlestickSeries({
      upColor: CHART_COLORS.positive,
      downColor: CHART_COLORS.negative,
      wickUpColor: CHART_COLORS.positive,
      wickDownColor: CHART_COLORS.negative,
      borderVisible: false,
      priceLineColor: CHART_COLORS.priceLine,
    });
    const data: SeriesDataItemTypeMap['Candlestick'][] = bars.map((b) => ({
      time: dayOf(b.timestamp) as unknown as UTCTimestamp,
      open: b.open,
      high: b.high,
      low: b.low,
      close: b.close,
    }));
    candle.setData(data);

    const line = (values: (number | null)[], color: string, title: string, style = LineStyle.Solid) => {
      const pts = toPoints(values, bars.map((b) => b.timestamp));
      if (pts.length) {
        chart
          .addLineSeries({ color, lineWidth: 2, lineStyle: style, title, priceLineVisible: false })
          .setData(pts.map((p) => ({ time: p.time as unknown as UTCTimestamp, value: p.value })));
      }
    };
    line(smaShort, CHART_COLORS.leaf, labelShort, LineStyle.Solid);
    line(smaLong, CHART_COLORS.teal, labelLong, LineStyle.Dashed);

    // Crosshair OHLC tooltip — real values from the hovered bar only.
    const tip = document.createElement('div');
    tip.style.cssText = [
      'position:absolute',
      'pointer-events:none',
      'z-index:5',
      'display:none',
      'padding:6px 9px',
      'border-radius:8px',
      `background:${CHART_COLORS.tooltipBg}`,
      `border:1px solid ${CHART_COLORS.tooltipBorder}`,
      `box-shadow:${CHART_COLORS.tooltipShadow}`,
      'font-size:11px',
      'line-height:1.5',
      `color:${CHART_COLORS.tooltipText}`,
      'font-variant-numeric:tabular-nums',
      'white-space:nowrap',
    ].join(';');
    el.appendChild(tip);

    chart.subscribeCrosshairMove((param) => {
      if (
        !param.time ||
        !param.point ||
        param.point.x < 0 ||
        param.point.y < 0 ||
        param.point.x > el.clientWidth ||
        param.point.y > height
      ) {
        tip.style.display = 'none';
        return;
      }
      const v = param.seriesData.get(candle) as
        | { open: number; high: number; low: number; close: number }
        | undefined;
      if (!v) {
        tip.style.display = 'none';
        return;
      }
      const row = (k: string, n: number) =>
        `<div style="display:flex;justify-content:space-between;gap:12px"><span style="color:${CHART_COLORS.tooltipMuted}">${k}</span><span>${n.toFixed(2)}</span></div>`;
      tip.innerHTML =
        `<div style="color:${CHART_COLORS.tooltipAccent};font-weight:600;margin-bottom:2px">${String(param.time)}</div>` +
        row('O', v.open) +
        row('H', v.high) +
        row('L', v.low) +
        row('C', v.close);
      tip.style.display = 'block';
      const x = Math.min(Math.max(param.point.x - 60, 4), Math.max(el.clientWidth - 140, 4));
      tip.style.left = `${x}px`;
      tip.style.top = '8px';
    });

    chart.timeScale().fitContent();
    return () => {
      chart.remove();
      chartRef.current = null;
    };
  }, [bars, smaShort, smaLong, labelShort, labelLong, height]);

  return (
    <div ref={elRef} className="relative w-full" role="img" aria-label="Price chart with moving averages" />
  );
}

export function RsiChart({ timestamps, values }: { timestamps: string[]; values: (number | null)[] }) {
  const elRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  useResponsive(chartRef, elRef);

  useEffect(() => {
    const el = elRef.current;
    if (!el) return;
    el.innerHTML = '';
    const chart = baseChart(el, 190);
    chartRef.current = chart;
    const pts = toPoints(values, timestamps);
    const series: ISeriesApi<'Line'> = chart.addLineSeries({
      color: CHART_COLORS.lavender,
      lineWidth: 2,
      priceLineVisible: false,
    });
    series.setData(pts.map((p) => ({ time: p.time as unknown as UTCTimestamp, value: p.value })));
    for (const level of [70, 30]) {
      chart.addLineSeries({
        color: CHART_COLORS.threshold,
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
      }).setData(pts.map((p) => ({ time: p.time as unknown as UTCTimestamp, value: level })));
    }
    chart.timeScale().fitContent();
    return () => {
      chart.remove();
      chartRef.current = null;
    };
  }, [timestamps, values]);

  return <div ref={elRef} className="relative w-full" role="img" aria-label="RSI chart" />;
}

export function MacdChart({ timestamps, macd, signal, hist }: {
  timestamps: string[];
  macd: (number | null)[];
  signal: (number | null)[];
  hist: (number | null)[];
}) {
  const elRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  useResponsive(chartRef, elRef);

  useEffect(() => {
    const el = elRef.current;
    if (!el) return;
    el.innerHTML = '';
    const chart = baseChart(el, 210);
    chartRef.current = chart;
    const map = (values: (number | null)[]) =>
      toPoints(values, timestamps).map((p) => ({ time: p.time as unknown as UTCTimestamp, value: p.value }));
    chart
      .addLineSeries({ color: CHART_COLORS.teal, lineWidth: 2, priceLineVisible: false })
      .setData(map(macd));
    chart
      .addLineSeries({
        color: CHART_COLORS.terracotta,
        lineWidth: 2,
        lineStyle: LineStyle.Dashed,
        priceLineVisible: false,
      })
      .setData(map(signal));
    const h = toPoints(hist, timestamps).map((p) => ({
      time: p.time as unknown as UTCTimestamp,
      value: p.value,
      color: p.value >= 0 ? CHART_COLORS.macdPositive : CHART_COLORS.macdNegative,
    }));
    if (h.length) chart.addHistogramSeries({ priceLineVisible: false }).setData(h);
    chart.timeScale().fitContent();
    return () => {
      chart.remove();
      chartRef.current = null;
    };
  }, [timestamps, macd, signal, hist]);

  return <div ref={elRef} className="relative w-full" role="img" aria-label="MACD chart" />;
}

export function PaperComparisonChart({ indexPoints, picksPoints, height = 300 }: {
  indexPoints: { time: string; value: number }[];
  picksPoints: { time: string; value: number }[];
  height?: number;
}) {
  const elRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  useResponsive(chartRef, elRef);

  useEffect(() => {
    const el = elRef.current;
    if (!el) return;
    el.innerHTML = '';
    const chart = baseChart(el, height);
    chartRef.current = chart;
    const line = (
      pts: { time: string; value: number }[],
      color: string,
      title: string,
      style = LineStyle.Solid,
    ) => {
      if (!pts.length) return;
      chart
        .addLineSeries({
          color,
          lineWidth: 2,
          lineStyle: style,
          title,
          priceLineVisible: false,
        })
        .setData(pts.map((p) => ({ time: p.time as unknown as UTCTimestamp, value: p.value })));
    };
    line(indexPoints, CHART_COLORS.teal, 'Index SIP', LineStyle.Dashed);
    line(picksPoints, CHART_COLORS.leaf, 'Bot picks', LineStyle.Solid);
    chart.timeScale().fitContent();
    return () => {
      chart.remove();
      chartRef.current = null;
    };
  }, [indexPoints, picksPoints, height]);

  return <div ref={elRef} className="relative w-full" role="img" aria-label="Paper vs index value chart" />;
}

export function VolumeChart({ timestamps, volume, avg, avgLabel }: {
  timestamps: string[];
  volume: (number | null)[];
  avg: (number | null)[];
  avgLabel: string;
}) {
  const elRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  useResponsive(chartRef, elRef);

  useEffect(() => {
    const el = elRef.current;
    if (!el) return;
    el.innerHTML = '';
    const chart = baseChart(el, 170);
    chartRef.current = chart;
    const vols = toPoints(volume, timestamps).map((p) => ({
      time: p.time as unknown as UTCTimestamp,
      value: p.value,
      color: CHART_COLORS.volumeBar,
    }));
    if (vols.length) chart.addHistogramSeries({ priceLineVisible: false }).setData(vols);
    const a = toPoints(avg, timestamps).map((p) => ({ time: p.time as unknown as UTCTimestamp, value: p.value }));
    if (a.length) {
      chart
        .addLineSeries({
          color: CHART_COLORS.sunflower,
          lineWidth: 2,
          lineStyle: LineStyle.Dashed,
          priceLineVisible: false,
        })
        .setData(a);
    }
    chart.timeScale().fitContent();
    return () => {
      chart.remove();
      chartRef.current = null;
    };
  }, [timestamps, volume, avg, avgLabel]);

  return <div ref={elRef} className="relative w-full" role="img" aria-label="Volume chart" />;
}
