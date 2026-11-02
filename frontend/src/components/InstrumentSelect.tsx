import { Field, Select } from './ui';
import type { MarketStatusItem } from '../api/types';

/** Reusable instrument picker bound to watchlist market status. */
export function InstrumentSelect({
  items,
  value,
  onChange,
  id,
  label = 'Instrument',
  includeNoData = false,
  compact = false,
}: {
  items: MarketStatusItem[];
  value: string;
  onChange: (value: string) => void;
  id: string;
  label?: string;
  includeNoData?: boolean;
  compact?: boolean;
}) {
  const list = includeNoData ? items : items.filter((i) => i.has_data);
  const select = (
    <Select id={id} value={value} onChange={(e) => onChange(e.target.value)} aria-label={label}>
      {list.length === 0 && <option value="">No instruments</option>}
      {list.map((i) => (
        <option key={`${i.symbol}|${i.exchange}`} value={`${i.symbol}|${i.exchange}`}>
          {i.symbol} ({i.exchange})
          {i.has_data ? '' : ' — no data'}
        </option>
      ))}
    </Select>
  );
  if (compact) return select;
  return (
    <Field label={label} htmlFor={id}>
      {select}
    </Field>
  );
}
