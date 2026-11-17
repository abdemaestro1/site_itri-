import { AlertTriangle, CheckCircle2 } from 'lucide-react';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../ui/Card';
import { EmptyState } from '../ui/EmptyState';
import { formatNumber, formatPercent, truncate } from '../../lib/format';

/**
 * Missing-value heatmap: one horizontal strip per column, one cell per sampled
 * row. Red cells are gaps — the shape instantly reveals whether missingness is
 * scattered or concentrated in a block of rows.
 */
export function MissingHeatmap({ missing }) {
  if (!missing) return null;

  const { heatmap, columns } = missing;
  const totalRows = heatmap?.row_labels?.length || 0;

  if (!totalRows || !heatmap.matrix?.length) {
    return (
      <EmptyState
        icon={CheckCircle2}
        title="No missing values"
        description="Every cell of this dataset is populated — nothing to impute here."
      />
    );
  }

  const worst = columns.filter((column) => column.missing > 0).slice(0, 12);

  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Missing value heatmap</CardTitle>
            <CardDescription>
              {formatNumber(missing.total_missing)} missing cells ({formatPercent(missing.total_pct, 2)})
              across {formatNumber(missing.rows_with_missing)} rows · showing {totalRows} sampled rows
            </CardDescription>
          </div>
        </CardHeader>
        <CardContent className="space-y-1.5">
          <div className="flex items-center gap-2 pb-1 text-[11px] text-faint">
            <span>column</span>
            <span className="flex-1" />
            <span className="flex items-center gap-1.5">
              <span className="h-2.5 w-4 rounded-sm bg-surface-3 ring-1 ring-inset ring-line" /> present
              <span className="ml-2 h-2.5 w-4 rounded-sm bg-danger/80" /> missing
            </span>
          </div>

          <div className="max-h-[420px] space-y-1 overflow-y-auto pr-1">
            {heatmap.matrix.map((row, rowIndex) => {
              const columnName = heatmap.columns[rowIndex];
              const meta = columns.find((column) => column.name === columnName);
              const missingCount = meta?.missing || 0;
              return (
                <div key={columnName} className="flex items-center gap-2">
                  <span
                    className="w-40 shrink-0 truncate text-right text-[11px] text-muted"
                    title={columnName}
                  >
                    {truncate(columnName, 24)}
                  </span>
                  <div className="flex h-3.5 min-w-0 flex-1 gap-px overflow-hidden rounded-sm">
                    {row.map((value, cellIndex) => (
                      <span
                        key={cellIndex}
                        className="h-full flex-1 transition-colors"
                        style={{
                          background: value > 0 ? 'rgb(239 68 68 / 0.85)' : 'rgb(16 185 129 / 0.16)',
                        }}
                        title={`${columnName} · row ${heatmap.row_labels[cellIndex]} · ${
                          value > 0 ? 'missing' : 'present'
                        }`}
                      />
                    ))}
                  </div>
                  <span className="w-20 shrink-0 text-right text-[11px] tabular-nums text-faint">
                    {missingCount ? formatNumber(missingCount) : '—'}
                  </span>
                </div>
              );
            })}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div>
            <CardTitle>Missing by column</CardTitle>
            <CardDescription>Worst offenders first</CardDescription>
          </div>
        </CardHeader>
        <CardContent className="space-y-2.5">
          {worst.length === 0 ? (
            <div className="flex items-center gap-2 rounded-lg bg-success/10 px-3 py-2.5 text-xs text-success">
              <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
              No missing values in any column.
            </div>
          ) : (
            worst.map((column) => (
              <div key={column.name} className="space-y-1">
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="truncate text-muted" title={column.name}>
                    {truncate(column.name, 28)}
                  </span>
                  <span className="shrink-0 tabular-nums text-fg">
                    {formatNumber(column.missing)}{' '}
                    <span className="text-faint">({formatPercent(column.pct, 2)})</span>
                  </span>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-surface-3">
                  <div
                    className={`h-full rounded-full ${
                      column.pct >= 30 ? 'bg-danger' : column.pct >= 5 ? 'bg-warning' : 'bg-brand'
                    }`}
                    style={{ width: `${Math.max(2, Math.min(100, column.pct))}%` }}
                  />
                </div>
              </div>
            ))
          )}

          <div className="mt-3 flex items-start gap-2 rounded-lg border border-line bg-surface-2 px-3 py-2.5 text-[11px] leading-relaxed text-muted">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warning" aria-hidden="true" />
            <span>
              {formatPercent(missing.rows_with_missing_pct, 1)} of rows contain at least one gap —
              row-wise deletion would discard that share of the dataset, which is why column-wise
              imputation is recommended instead.
            </span>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
