import { useMemo, useState } from 'react';
import { Grid3x3, Info, ShieldCheck } from 'lucide-react';
import { useApp } from '../../store/AppContext';
import { Badge } from '../ui/Badge';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../ui/Card';
import { EmptyState } from '../ui/EmptyState';
import { SegmentedControl } from '../ui/SegmentedControl';
import { Table, Tbody, Td, Th, Thead, Tr } from '../ui/Table';
import { formatNumber, formatPercent, truncate } from '../../lib/format';
import { cn } from '../../lib/cn';

/**
 * Confusion matrix (error matrix) for supervised classification runs.
 *
 * The heatmap is plain CSS grid — no charting dependency — with rows = actual
 * class and columns = predicted class. Cells can be shown as raw counts or
 * row-normalised shares; every cell carries a tooltip naming the actual and
 * predicted class, the row count and that row's share.
 *
 * Leakage contract (mirrors the backend): the matrix is computed on the
 * held-out test split only — never on a training row and never on an SMOTE
 * synthetic row.
 */

const LABEL_MAX = 18;

// Brand indigo as raw RGB so the alpha can be dialled per cell.
const BRAND_RGB = '99 102 241';
const SUCCESS_RGB = '16 185 129';
const DANGER_RGB = '239 68 68';

function cellStyle(value, rowMax, diagonal) {
  // Diagonal (correct) reads green, off-diagonal (errors) red; intensity
  // follows the share of the actual row so a dominant class stands out.
  const ratio = rowMax > 0 ? Math.max(0, Math.min(1, value / rowMax)) : 0;
  const alpha = value === 0 ? 0.05 : 0.14 + ratio * 0.66;
  const rgb = diagonal ? SUCCESS_RGB : DANGER_RGB;
  return { background: `rgb(${rgb} / ${alpha.toFixed(3)})` };
}

export function ConfusionMatrixCard() {
  const { confusion, execution, config, busy, restoring } = useApp();
  const [mode, setMode] = useState('counts');

  // Not applicable at all → render nothing (regression / unsupervised).
  if (config && (config.learning_type !== 'supervised' || config.task === 'regression')) {
    return null;
  }

  if (busy.execute) {
    return (
      <Card className="animate-fade-up">
        <CardHeader>
          <div>
            <CardTitle className="flex items-center gap-2">
              <Grid3x3 className="h-4 w-4 text-brand-400" aria-hidden="true" />
              Confusion matrix
            </CardTitle>
            <CardDescription>Evaluating the held-out test split…</CardDescription>
          </div>
        </CardHeader>
        <CardContent>
          <div className="flex h-40 items-center justify-center rounded-lg border border-dashed border-line-strong text-xs text-muted">
            Fitting the default classifier on the training split, then scoring the held-out rows.
          </div>
        </CardContent>
      </Card>
    );
  }

  if (!execution) return null;

  if (!confusion) {
    // Eligible setup but no matrix — surface the backend's own explanation.
    const reason =
      execution.metrics?.confusion_reason ||
      'The confusion matrix was not computed for this run.';
    return (
      <Card className="animate-fade-up">
        <CardHeader>
          <div>
            <CardTitle className="flex items-center gap-2">
              <Grid3x3 className="h-4 w-4 text-faint" aria-hidden="true" />
              Confusion matrix
            </CardTitle>
            <CardDescription>Not applicable for this run</CardDescription>
          </div>
          <Badge variant="outline">not computed</Badge>
        </CardHeader>
        <CardContent>
          <EmptyState
            icon={Info}
            title="No confusion matrix"
            description={reason}
            className="py-8"
          />
        </CardContent>
      </Card>
    );
  }

  const { labels, matrix, normalized, per_class: perClass, binary } = confusion;
  const size = labels.length;
  const rowMaxes = matrix.map((row) => Math.max(...row));
  const showNormalized = mode === 'normalized';
  const values = showNormalized ? normalized : matrix;

  const accuracyPct = (confusion.accuracy * 100).toFixed(1);

  return (
    <Card className="animate-fade-up">
      <CardHeader>
        <div>
          <CardTitle className="flex items-center gap-2">
            <Grid3x3 className="h-4 w-4 text-brand-400" aria-hidden="true" />
            Confusion matrix
          </CardTitle>
          <CardDescription>
            Rows = actual class · columns = predicted class · {formatNumber(confusion.total)}{' '}
            held-out test rows ({confusion.scope})
          </CardDescription>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={confusion.accuracy >= 0.8 ? 'success' : 'warning'}>
            accuracy {accuracyPct}%
          </Badge>
          <Badge variant="info">macro-F1 {formatPercent(confusion.macro_f1 * 100, 1)}</Badge>
          <SegmentedControl
            size="sm"
            ariaLabel="Confusion matrix value mode"
            value={mode}
            onChange={setMode}
            options={[
              { value: 'counts', label: 'Counts' },
              { value: 'normalized', label: 'Normalized' },
            ]}
          />
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        {/* ---------------- heatmap ---------------- */}
        <div className="overflow-x-auto pb-1">
          <div
            className="grid min-w-max gap-px"
            style={{
              gridTemplateColumns: `minmax(110px, max-content) repeat(${size}, minmax(64px, 1fr))`,
            }}
            role="table"
            aria-label="Confusion matrix"
          >
            {/* header */}
            <div
              role="columnheader"
              className="sticky left-0 z-10 flex items-center bg-surface px-2 py-1.5 text-[10px] font-semibold uppercase tracking-wide text-faint"
            >
              Actual \ predicted
            </div>
            {labels.map((label) => (
              <div
                key={`col-${label}`}
                role="columnheader"
                title={String(label)}
                className="truncate bg-surface px-2 py-1.5 text-center text-[11px] font-semibold text-fg"
              >
                {truncate(String(label), LABEL_MAX)}
              </div>
            ))}

            {/* rows */}
            {labels.map((actual, rowIndex) => (
              <div key={`row-${actual}`} className="contents" role="row">
                <div
                  role="rowheader"
                  title={String(actual)}
                  className="sticky left-0 z-10 flex items-center truncate bg-surface px-2 py-1.5 text-[11px] font-semibold text-fg"
                >
                  {truncate(String(actual), LABEL_MAX)}
                </div>
                {labels.map((predicted, colIndex) => {
                  const count = matrix[rowIndex][colIndex];
                  const share = normalized[rowIndex][colIndex];
                  const value = values[rowIndex][colIndex];
                  const diagonal = rowIndex === colIndex;
                  return (
                    <div
                      key={`${actual}-${predicted}`}
                      role="cell"
                      title={`Actual ${actual} -> predicted ${predicted}: ${formatNumber(
                        count,
                      )} rows (${formatPercent(share * 100, 1)})`}
                      className={cn(
                        'flex items-center justify-center px-1 py-1.5 text-[11px] font-semibold tabular-nums ring-1 ring-inset',
                        diagonal ? 'ring-brand/30' : 'ring-line/70',
                        count === 0 && 'text-faint',
                        count > 0 && 'text-fg',
                      )}
                      style={cellStyle(value, showNormalized ? 1 : rowMaxes[rowIndex], diagonal)}
                    >
                      {showNormalized
                        ? `${(share * 100).toFixed(share > 0 && share < 0.01 ? 1 : 0)}%`
                        : formatNumber(count)}
                    </div>
                  );
                })}
              </div>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-[10px] text-faint">
          <span className="inline-flex items-center gap-1.5">
            <span
              className="h-2.5 w-4 rounded-sm ring-1 ring-inset ring-success/30"
              style={{ background: `rgb(${SUCCESS_RGB} / 0.7)` }}
            />
            correct (diagonal)
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span
              className="h-2.5 w-4 rounded-sm ring-1 ring-inset ring-danger/30"
              style={{ background: `rgb(${DANGER_RGB} / 0.7)` }}
            />
            misclassified
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span
              className="h-2.5 w-4 rounded-sm ring-1 ring-inset ring-line"
              style={{ background: `rgb(${BRAND_RGB} / 0.12)` }}
            />
            shade = share of the actual row
          </span>
        </div>

        {/* ---------------- per-class metrics ---------------- */}
        <div className="rounded-lg border border-line bg-surface-2/60 p-3">
          <p className="label-caps mb-2">Per-class metrics</p>
          <div className="max-h-[280px] overflow-y-auto pr-1">
            <Table>
              <Thead>
                <Tr>
                  <Th>Class</Th>
                  <Th>Precision</Th>
                  <Th>Recall</Th>
                  <Th>F1</Th>
                  <Th>Support</Th>
                </Tr>
              </Thead>
              <Tbody>
                {perClass.map((entry) => (
                  <Tr key={String(entry.label)}>
                    <Td className="font-medium text-fg" title={String(entry.label)}>
                      {truncate(String(entry.label), LABEL_MAX)}
                    </Td>
                    <Td className="tabular-nums text-muted">
                      {formatPercent(entry.precision * 100, 1)}
                    </Td>
                    <Td className="tabular-nums text-muted">{formatPercent(entry.recall * 100, 1)}</Td>
                    <Td className="tabular-nums text-fg">{formatPercent(entry.f1 * 100, 1)}</Td>
                    <Td className="tabular-nums text-muted">{formatNumber(entry.support)}</Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-muted">
            <span>
              weighted-F1 {formatPercent(confusion.weighted_f1 * 100, 1)} · model{' '}
              <code className="rounded bg-surface px-1 py-px font-mono text-[10px] text-fg">
                {confusion.model}
              </code>
            </span>
          </div>
        </div>

        {/* ---------------- binary tp/fp/fn/tn ---------------- */}
        {binary ? (
          <div className="rounded-lg border border-line bg-surface-2/60 p-3">
            <p className="label-caps mb-2">
              Binary breakdown · positive class = {String(binary.positive_label)}
            </p>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {[
                ['True positives', binary.tp, 'text-success'],
                ['False positives', binary.fp, 'text-warning'],
                ['False negatives', binary.fn, 'text-warning'],
                ['True negatives', binary.tn, 'text-success'],
              ].map(([label, value, tone]) => (
                <div key={label} className="rounded bg-surface px-2.5 py-2">
                  <p className="text-[10px] uppercase tracking-wide text-faint">{label}</p>
                  <p className={cn('mt-1 text-sm font-semibold tabular-nums', tone)}>
                    {formatNumber(value)}
                  </p>
                </div>
              ))}
            </div>
          </div>
        ) : null}

        {/* ---------------- leakage contract ---------------- */}
        <p className="flex items-start gap-1.5 text-[11px] leading-relaxed text-muted">
          <ShieldCheck className="mt-px h-3.5 w-3.5 shrink-0 text-success" aria-hidden="true" />
          <span>
            Leakage-safe: the classifier was fitted on the training split (plus any SMOTE
            synthetic tail) and scored only on the {formatNumber(confusion.total)} held-out test
            rows — no training row and no synthetic row entered this matrix.
            {confusion.synthetic_rows_in_eval > 0
              ? ` (${formatNumber(confusion.synthetic_rows_in_eval)} synthetic row(s) were excluded defensively.)`
              : ''}
          </span>
        </p>
      </CardContent>
    </Card>
  );
}
