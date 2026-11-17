import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Database,
  Layers,
  MemoryStick,
  Rows3,
} from 'lucide-react';
import { StatTile } from '../ui/StatTile';
import { formatNumber, formatPercent } from '../../lib/format';

/** KPI row summarising the dataset overview returned by the profile endpoint. */
export function OverviewCards({ overview }) {
  if (!overview) return null;

  const completenessTone =
    overview.complete_rows_pct >= 90 ? 'success' : overview.complete_rows_pct >= 60 ? 'warning' : 'danger';

  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
      <StatTile
        label="Observations"
        value={formatNumber(overview.rows)}
        sublabel={`${formatNumber(overview.complete_rows)} complete rows`}
        icon={Rows3}
      />
      <StatTile
        label="Features"
        value={formatNumber(overview.columns)}
        sublabel={`${overview.numeric_count} numeric · ${overview.categorical_count} categorical`}
        icon={Layers}
      />
      <StatTile
        label="Missing cells"
        value={formatPercent(overview.missing_pct)}
        sublabel={`${formatNumber(overview.missing_cells)} empty`}
        icon={AlertTriangle}
        tone={overview.missing_pct > 10 ? 'danger' : overview.missing_pct > 0 ? 'warning' : 'success'}
      />
      <StatTile
        label="Completeness"
        value={formatPercent(overview.complete_rows_pct)}
        sublabel="rows with no gaps"
        icon={CheckCircle2}
        tone={completenessTone}
      />
      <StatTile
        label="Duplicates"
        value={formatNumber(overview.duplicate_rows)}
        sublabel="exact copies"
        icon={Database}
        tone={overview.duplicate_rows > 0 ? 'warning' : 'success'}
      />
      <StatTile
        label="Memory"
        value={`${overview.memory_mb} MB`}
        sublabel="deep usage"
        icon={MemoryStick}
        tone="brand"
      />
    </div>
  );
}

/** Small strip with the semantic type distribution (used under the KPIs). */
export function KindBreakdown({ overview }) {
  if (!overview) return null;
  const items = [
    { label: 'Numeric', value: overview.numeric_count, className: 'bg-sky-500' },
    { label: 'Categorical', value: overview.categorical_count, className: 'bg-violet-500' },
    { label: 'Boolean', value: overview.boolean_count, className: 'bg-teal-500' },
    { label: 'Datetime', value: overview.datetime_count, className: 'bg-amber-500' },
    { label: 'Text', value: overview.text_count, className: 'bg-rose-500' },
    { label: 'Identifier', value: overview.identifier_count, className: 'bg-zinc-500' },
  ].filter((item) => item.value > 0);

  const total = items.reduce((sum, item) => sum + item.value, 0) || 1;

  return (
    <div className="panel flex flex-wrap items-center gap-4 px-4 py-3">
      <span className="flex items-center gap-2 text-xs font-medium text-muted">
        <Activity className="h-3.5 w-3.5 text-brand-400" aria-hidden="true" />
        Type distribution
      </span>
      <div className="flex h-2 min-w-[180px] flex-1 overflow-hidden rounded-full bg-surface-3">
        {items.map((item) => (
          <div
            key={item.label}
            className={item.className}
            style={{ width: `${(item.value / total) * 100}%` }}
            title={`${item.label}: ${item.value}`}
          />
        ))}
      </div>
      <div className="flex flex-wrap gap-3">
        {items.map((item) => (
          <span key={item.label} className="flex items-center gap-1.5 text-[11px] text-muted">
            <span className={`h-2 w-2 rounded-full ${item.className}`} aria-hidden="true" />
            {item.label} <span className="tabular-nums text-fg">{item.value}</span>
          </span>
        ))}
      </div>
    </div>
  );
}
