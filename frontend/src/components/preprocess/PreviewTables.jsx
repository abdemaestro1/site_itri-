import { ArrowRight, Info, Rows3, Table2 } from 'lucide-react';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../ui/Card';
import { Badge } from '../ui/Badge';
import { Callout } from '../ui/Feedback';
import { EmptyState } from '../ui/EmptyState';
import { Button } from '../ui/Button';
import { formatCell, formatNumber } from '../../lib/format';
import { cn } from '../../lib/cn';

/**
 * One side of the comparison. Rows are plain arrays (backend `_table()`), the
 * original row labels arrive in a parallel `index` array so the reader can
 * line both tables up by source row.
 */
function DataGrid({ title, subtitle, columns, rows, index, tone, removedNote, onRefresh, loading }) {
  const columnCount = columns?.length || 0;

  return (
    <div className="flex min-w-0 flex-col">
      <div className="mb-2 flex items-center justify-between gap-2">
        <div className="min-w-0">
          <p
            className={cn(
              'flex items-center gap-1.5 text-xs font-semibold',
              tone === 'after' ? 'text-success' : 'text-muted',
            )}
          >
            <span
              className={cn('h-1.5 w-1.5 rounded-full', tone === 'after' ? 'bg-success' : 'bg-faint')}
              aria-hidden="true"
            />
            {title}
          </p>
          <p className="truncate text-[11px] text-faint">{subtitle}</p>
        </div>
        <Badge variant={tone === 'after' ? 'success' : 'default'} className="shrink-0">
          {formatNumber(columnCount)} cols
        </Badge>
      </div>

      <div className="max-h-[420px] overflow-auto rounded-lg border border-line">
        <table className="w-full border-collapse text-xs">
          <thead className="sticky top-0 z-10 bg-surface-2 shadow-[0_1px_0_0_rgb(var(--border))]">
            <tr>
              <th className="px-2 py-2 text-left font-semibold text-faint">row</th>
              {(columns || []).map((column) => (
                <th
                  key={column}
                  className="whitespace-nowrap px-2 py-2 text-left font-semibold text-faint"
                  title={column}
                >
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {(rows || []).map((row, rowIndex) => (
              <tr key={`${index?.[rowIndex] ?? rowIndex}-${rowIndex}`} className="hover:bg-surface-2/60">
                <td className="px-2 py-1.5 tabular-nums text-faint">{index?.[rowIndex] ?? rowIndex}</td>
                {(columns || []).map((column, columnIndex) => {
                  const value = Array.isArray(row) ? row[columnIndex] : row?.[column];
                  const isMissing = value === null || value === undefined;
                  return (
                    <td
                      key={column}
                      className={cn(
                        'max-w-[190px] truncate px-2 py-1.5',
                        isMissing ? 'text-danger/80' : 'text-fg',
                      )}
                      title={isMissing ? 'missing' : String(value)}
                    >
                      {isMissing ? 'NaN' : formatCell(value)}
                    </td>
                  );
                })}
              </tr>
            ))}
            {!rows?.length ? (
              <tr>
                <td colSpan={columnCount + 1} className="px-3 py-6 text-center text-muted">
                  No rows to show.
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>

      {removedNote ? (
        <p className="mt-1.5 flex items-center gap-1.5 text-[11px] text-warning">
          <Rows3 className="h-3 w-3 shrink-0" aria-hidden="true" />
          {removedNote}
        </p>
      ) : null}
    </div>
  );
}

/**
 * Side-by-side before/after preview produced by fitting on a capped training
 * split only; the notes state exactly which rows each statistic was fitted on.
 */
export function PreviewTables({ preview, loading, onRefresh }) {
  if (!preview) {
    return (
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Before / after preview</CardTitle>
            <CardDescription>Live comparison of raw vs transformed rows</CardDescription>
          </div>
        </CardHeader>
        <CardContent>
          <EmptyState
            icon={Table2}
            title="No preview yet"
            description="Generate a preview to fit the pipeline on a capped training split and compare the first rows side by side."
            action={
              <Button onClick={onRefresh} loading={loading} size="sm">
                Generate preview
              </Button>
            }
          />
        </CardContent>
      </Card>
    );
  }

  const before = preview.before || { columns: [], rows: [], index: [] };
  const after = preview.after || { columns: [], rows: [], index: [] };
  const removed = preview.removed_rows || [];

  const removedNote = removed.length
    ? `${removed.length} of the ${preview.sample_rows} sampled row(s) fall outside the fitted IQR fences (original rows ${removed.slice(0, 6).join(', ')}${removed.length > 6 ? ', …' : ''})`
    : null;

  return (
    <Card className="animate-fade-up">
      <CardHeader>
        <div>
          <CardTitle className="flex items-center gap-2">
            Before / after preview
            <ArrowRight className="h-3.5 w-3.5 text-faint" aria-hidden="true" />
          </CardTitle>
          <CardDescription>
            {formatNumber(preview.sample_rows)} sampled rows · {formatNumber(preview.fit_rows)}{' '}
            training rows used for fitting · {preview.split_strategy} split
          </CardDescription>
        </div>
        <Button variant="secondary" size="sm" onClick={onRefresh} loading={loading}>
          Refresh
        </Button>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid gap-5 2xl:grid-cols-2">
          <DataGrid
            title="Before — raw import"
            subtitle={`${formatNumber(before.columns.length)} columns, original dtypes`}
            columns={before.columns}
            rows={before.rows}
            index={before.index}
            tone="before"
          />
          <DataGrid
            title="After — transformed"
            subtitle={`${formatNumber(after.columns.length)} columns, leakage-safe output`}
            columns={after.columns}
            rows={after.rows}
            index={after.index}
            tone="after"
            removedNote={removedNote}
          />
        </div>

        {preview.notes?.length ? (
          <div className="space-y-1.5">
            {preview.notes.map((note) => (
              <Callout key={note} tone="info" className="py-2">
                <span className="flex items-start gap-1.5">
                  <Info className="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
                  <span>{note}</span>
                </span>
              </Callout>
            ))}
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
