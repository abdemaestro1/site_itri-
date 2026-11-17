/* Formatting helpers shared by every page. */

const numberFormatter = new Intl.NumberFormat('en-US');
const compactFormatter = new Intl.NumberFormat('en-US', {
  notation: 'compact',
  maximumFractionDigits: 1,
});

export function formatNumber(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
  return numberFormatter.format(Number(value));
}

export function formatCompact(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
  return compactFormatter.format(Number(value));
}

export function formatPercent(value, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
  const number = Number(value);
  return `${number.toFixed(Math.abs(number) >= 100 ? 0 : digits)} %`;
}

export function formatDecimal(value, digits = 3) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
  const number = Number(value);
  if (number !== 0 && Math.abs(number) < 0.0001) return number.toExponential(2);
  if (Number.isInteger(number)) return String(number);
  return number.toFixed(digits);
}

export function formatBytes(bytes) {
  if (!bytes && bytes !== 0) return '—';
  const units = ['B', 'KB', 'MB', 'GB'];
  let value = Number(bytes);
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  return `${value.toFixed(index === 0 ? 0 : 1)} ${units[index]}`;
}

export function formatDuration(ms) {
  if (ms === null || ms === undefined) return '—';
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

/** Render a table cell value that may be null / object / date. */
export function formatCell(value) {
  if (value === null || value === undefined) return null;
  if (typeof value === 'boolean') return value ? 'true' : 'false';
  if (typeof value === 'number') {
    if (Number.isInteger(value)) return String(value);
    return Math.abs(value) >= 1000 || (value !== 0 && Math.abs(value) < 0.001)
      ? value.toPrecision(4)
      : String(Number(value.toFixed(6)));
  }
  if (Array.isArray(value)) return value.join(', ');
  return String(value);
}

export function kindMeta(kind) {
  return (
    {
      numeric: { label: 'Numeric', className: 'bg-sky-500/15 text-sky-500 ring-sky-500/30' },
      categorical: {
        label: 'Categorical',
        className: 'bg-violet-500/15 text-violet-500 ring-violet-500/30',
      },
      boolean: { label: 'Boolean', className: 'bg-teal-500/15 text-teal-500 ring-teal-500/30' },
      datetime: { label: 'Datetime', className: 'bg-amber-500/15 text-amber-500 ring-amber-500/30' },
      text: { label: 'Text', className: 'bg-rose-500/15 text-rose-500 ring-rose-500/30' },
      identifier: { label: 'ID', className: 'bg-zinc-500/15 text-zinc-400 ring-zinc-500/30' },
    }[kind] || { label: kind, className: 'bg-zinc-500/15 text-zinc-400 ring-zinc-500/30' }
  );
}

export function severityMeta(severity) {
  return (
    {
      high: { label: 'High', className: 'bg-danger/15 text-danger ring-danger/30' },
      medium: { label: 'Medium', className: 'bg-warning/15 text-warning ring-warning/30' },
      low: { label: 'Low', className: 'bg-success/15 text-success ring-success/30' },
    }[severity] || { label: severity, className: 'bg-zinc-500/15 text-zinc-400 ring-zinc-500/30' }
  );
}

export function statusMeta(status) {
  return (
    {
      recommended: {
        label: 'Recommended',
        className: 'bg-brand/15 text-brand-400 ring-brand/30',
        dot: 'bg-brand',
      },
      custom: {
        label: 'Custom',
        className: 'bg-violet-500/15 text-violet-400 ring-violet-500/30',
        dot: 'bg-violet-400',
      },
      bypassed: {
        label: 'Bypassed',
        className: 'bg-zinc-500/15 text-zinc-400 ring-zinc-500/30',
        dot: 'bg-zinc-400',
      },
      dropped: {
        label: 'Dropped',
        className: 'bg-danger/15 text-danger ring-danger/30',
        dot: 'bg-danger',
      },
      target: {
        label: 'Target',
        className: 'bg-success/15 text-success ring-success/30',
        dot: 'bg-success',
      },
      auto: {
        label: 'Auto',
        className: 'bg-sky-500/15 text-sky-400 ring-sky-500/30',
        dot: 'bg-sky-400',
      },
    }[status] || {
      label: status,
      className: 'bg-zinc-500/15 text-zinc-400 ring-zinc-500/30',
      dot: 'bg-zinc-400',
    }
  );
}

export function healthMeta(score) {
  if (score >= 85) return { label: 'Healthy', className: 'text-success', bar: 'bg-success' };
  if (score >= 60) return { label: 'Fair', className: 'text-warning', bar: 'bg-warning' };
  return { label: 'At risk', className: 'text-danger', bar: 'bg-danger' };
}

export function correlationColor(value) {
  if (value === null || value === undefined) return 'rgb(var(--surface-2))';
  const magnitude = Math.abs(Number(value));
  if (Number(value) > 0) {
    const alpha = 0.12 + magnitude * 0.85;
    return `rgb(99 102 241 / ${alpha.toFixed(3)})`;
  }
  const alpha = 0.12 + magnitude * 0.85;
  return `rgb(244 114 182 / ${alpha.toFixed(3)})`;
}

export function truncate(text, max = 42) {
  const value = String(text ?? '');
  return value.length > max ? `${value.slice(0, max - 1)}…` : value;
}

/**
 * The backend writes justifications with light markdown (`**bold**`,
 * `` `code` ``). Rendering happens in plain DOM text, so flatten it here
 * instead of leaking asterisks into the UI.
 */
export function plainText(value) {
  return String(value ?? '')
    .replace(/\*\*(.+?)\*\*/g, '$1')
    .replace(/`([^`]+)`/g, '$1');
}
