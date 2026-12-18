import { useMemo, useState } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  FileText,
  PlayCircle,
  RotateCcw,
  Scissors,
  ShieldCheck,
  Table2,
  Trash2,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../store/AppContext';
import { PageHeader } from '../components/layout/PageHeader';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Callout } from '../components/ui/Feedback';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/Card';
import { Modal } from '../components/ui/Modal';
import { Table, Tbody, Td, Th, Thead, Tr } from '../components/ui/Table';
import { StatTile } from '../components/ui/StatTile';
import { EmptyState } from '../components/ui/EmptyState';
import { Spinner } from '../components/ui/Spinner';
import { ConfusionMatrixCard } from '../components/preprocess/ConfusionMatrixCard';
import { formatBytes, formatDuration, formatNumber, formatPercent, plainText, statusMeta } from '../lib/format';
import { cn } from '../lib/cn';

function Delta({ before, after, unit = '', digits = 0, inverse = false }) {
  const difference = Number(after) - Number(before);
  const improved = inverse ? difference <= 0 : difference >= 0;
  const isFlat = Math.abs(difference) < 1e-9;
  const formatted =
    isFlat
      ? 'no change'
      : `${difference > 0 ? '+' : ''}${difference.toFixed(digits)}${unit}`;
  return (
    <span
      className={cn(
        'text-xs font-semibold tabular-nums',
        isFlat ? 'text-faint' : improved ? 'text-success' : 'text-warning',
      )}
    >
      {formatted}
    </span>
  );
}

const METRIC_ROWS = [
  { key: 'rows', label: 'Rows', digits: 0 },
  { key: 'columns', label: 'Columns', digits: 0 },
  { key: 'missing', label: 'Missing cells', digits: 0, inverse: true },
  { key: 'missing_pct', label: 'Missing %', digits: 3, unit: ' pts', inverse: true, percent: true },
  { key: 'duplicates', label: 'Duplicate rows', digits: 0, inverse: true },
  { key: 'outliers', label: 'Outlier values (1.5 × IQR)', digits: 0, inverse: true },
  { key: 'completeness', label: 'Completeness %', digits: 3, unit: ' pts', percent: true },
  { key: 'memory_mb', label: 'Memory (MB)', digits: 3 },
];

export function ExportPage() {
  const { dataset, config, execution, executePipeline, downloadClean, downloadReport, busy, closeSession } =
    useApp();
  const navigate = useNavigate();
  const [confirmReset, setConfirmReset] = useState(false);

  const metrics = execution?.metrics;
  const split = execution?.split;

  const metricValue = (row, side) => {
    const suffix = row.percent ? `_${side}` : side === 'before' ? '_before' : '_after';
    return metrics?.[`${row.key}${suffix}`];
  };

  const qualityRows = useMemo(() => {
    if (!metrics) return [];
    return METRIC_ROWS.map((row) => ({
      ...row,
      before: metricValue(row, 'before'),
      after: metricValue(row, 'after'),
    }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [metrics]);

  const handleReset = async () => {
    setConfirmReset(false);
    const done = await closeSession(true);
    if (done) navigate('/import');
  };

  const downloadButtons = (
    <div className="grid gap-3 sm:grid-cols-3">
      <button
        type="button"
        onClick={() => downloadClean('csv')}
        disabled={Boolean(busy.download)}
        className="group flex items-start gap-3 rounded-xl border border-line bg-surface-2/60 p-4 text-left transition-all hover:border-brand/50 hover:bg-surface-2 disabled:opacity-60"
      >
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-success/15 text-success ring-1 ring-inset ring-success/30">
          <Table2 className="h-5 w-5" aria-hidden="true" />
        </span>
        <span className="min-w-0">
          <span className="block text-sm font-semibold text-fg">Clean dataset (.csv)</span>
          <span className="mt-0.5 block text-[11px] leading-relaxed text-muted">
            UTF-8 with BOM, no index column — ready for Excel or pandas
          </span>
        </span>
      </button>

      <button
        type="button"
        onClick={() => downloadClean('xlsx')}
        disabled={Boolean(busy.download)}
        className="group flex items-start gap-3 rounded-xl border border-line bg-surface-2/60 p-4 text-left transition-all hover:border-brand/50 hover:bg-surface-2 disabled:opacity-60"
      >
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-brand/15 text-brand-400 ring-1 ring-inset ring-brand/30">
          <FileSpreadsheet className="h-5 w-5" aria-hidden="true" />
        </span>
        <span className="min-w-0">
          <span className="block text-sm font-semibold text-fg">Clean dataset (.xlsx)</span>
          <span className="mt-0.5 block text-[11px] leading-relaxed text-muted">
            Native Excel workbook with preserved column order
          </span>
        </span>
      </button>

      <button
        type="button"
        onClick={downloadReport}
        disabled={Boolean(busy.report)}
        className="group flex items-start gap-3 rounded-xl border border-line bg-surface-2/60 p-4 text-left transition-all hover:border-brand/50 hover:bg-surface-2 disabled:opacity-60"
      >
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-warning/15 text-warning ring-1 ring-inset ring-warning/30">
          <FileText className="h-5 w-5" aria-hidden="true" />
        </span>
        <span className="min-w-0">
          <span className="block text-sm font-semibold text-fg">Automated report (.xlsx)</span>
          <span className="mt-0.5 block text-[11px] leading-relaxed text-muted">
            9 sheets: overview, statistics, anomalies, transformations, before/after, confusion
            matrix
          </span>
        </span>
      </button>
    </div>
  );

  return (
    <div className="mx-auto max-w-[1400px]">
      <PageHeader
        eyebrow="Step 5 of 5"
        title="Execution & export"
        description="Fit the pipeline on the training split only, inspect the quality delta, then download the cleaned dataset and the automated Excel report."
        actions={
          <>
            <Button variant="ghost" size="sm" onClick={() => setConfirmReset(true)}>
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
              Start over
            </Button>
            {!execution ? (
              <Button variant="secondary" onClick={() => navigate('/preprocessing')}>
                Back to cleaning
              </Button>
            ) : null}
          </>
        }
      />

      {/* ---------------- run card ---------------- */}
      <Card className="mb-5 animate-fade-up">
        <CardContent className="flex flex-col gap-5 py-6 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex min-w-0 items-start gap-4">
            <span
              className={cn(
                'flex h-12 w-12 shrink-0 items-center justify-center rounded-xl ring-1 ring-inset',
                execution
                  ? 'bg-success/15 text-success ring-success/30'
                  : 'bg-brand/15 text-brand-400 ring-brand/30',
              )}
            >
              {execution ? (
                <CheckCircle2 className="h-6 w-6" aria-hidden="true" />
              ) : (
                <PlayCircle className="h-6 w-6" aria-hidden="true" />
              )}
            </span>
            <div className="min-w-0">
              <h3 className="text-sm font-semibold text-fg">
                {execution
                  ? `Pipeline executed in ${formatDuration(execution.elapsed_ms)}`
                  : 'Ready to run the cleaning pipeline'}
              </h3>
              <p className="mt-1 max-w-2xl text-xs leading-relaxed text-muted">
                {execution
                  ? `${formatNumber(execution.rows_in)} → ${formatNumber(execution.rows_out)} rows · ${formatNumber(execution.columns_in)} → ${formatNumber(execution.columns_out)} columns. Imputers, scalers and encoders were fitted on the training split only.${execution.smote?.applied ? ` SMOTE added ${formatNumber(execution.smote.synthetic_rows)} synthetic rows from the training split.` : ''}`
                  : 'Every selected action is compiled into per-feature sklearn pipelines, fitted on the training split only, then applied to the full table — the held-out rows never contribute a statistic.'}
              </p>
              {execution ? (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  <Badge variant="success">
                    {formatNumber(execution.applied.length)} features processed
                  </Badge>
                  <Badge variant="info">{split?.strategy} split</Badge>
                  <Badge variant="brand">
                    {formatNumber(split?.train_rows)} fit / {formatNumber(split?.test_rows)} held out
                  </Badge>
                  {execution.smote?.applied ? (
                    <Badge variant="violet">
                      SMOTE +{formatNumber(execution.smote.synthetic_rows)} synthetic (
                      {execution.smote.method})
                    </Badge>
                  ) : null}
                  {execution.confusion ? (
                    <Badge
                      variant={
                        execution.confusion.accuracy >= 0.8 ? 'success' : 'warning'
                      }
                    >
                      accuracy {formatPercent(execution.confusion.accuracy * 100, 1)} ·{' '}
                      {execution.confusion.labels.length} classes
                    </Badge>
                  ) : null}
                </div>
              ) : null}
              {execution?.confusion ? (
                <p className="mt-2 max-w-2xl text-[11px] leading-relaxed text-muted">
                  Classification accuracy on the {formatNumber(execution.confusion.total)}{' '}
                  held-out test rows:{' '}
                  <span className="font-semibold text-fg">
                    {formatPercent(execution.confusion.accuracy * 100, 1)}
                  </span>{' '}
                  · macro-F1 {formatPercent(execution.confusion.macro_f1 * 100, 1)} · fitted on{' '}
                  {formatNumber(execution.confusion.train_rows)} training rows (plus any SMOTE
                  synthetic tail), scored on held-out rows only.
                </p>
              ) : null}
            </div>
          </div>

          <div className="flex shrink-0 flex-wrap gap-2">
            <Button
              size="lg"
              onClick={executePipeline}
              loading={Boolean(busy.execute)}
              variant={execution ? 'secondary' : 'primary'}
            >
              {execution ? 'Re-run pipeline' : 'Execute pipeline'}
            </Button>
            {execution ? (
              <Button variant="ghost" onClick={() => navigate('/preprocessing')}>
                <ArrowRight className="h-4 w-4 rotate-180" aria-hidden="true" />
                Adjust cleaning
              </Button>
            ) : null}
          </div>
        </CardContent>
      </Card>

      {!execution && !busy.execute ? (
        <EmptyState
          icon={ShieldCheck}
          title="No execution yet"
          description="Run the pipeline to materialise the clean dataset. You can return to the Cleaning Hub to change any action first — decisions are preserved."
          action={
            <div className="flex gap-2">
              <Button onClick={executePipeline} loading={Boolean(busy.execute)}>
                <PlayCircle className="h-4 w-4" aria-hidden="true" />
                Execute pipeline
              </Button>
              <Button variant="secondary" onClick={() => navigate('/preprocessing')}>
                Review cleaning decisions
              </Button>
            </div>
          }
        />
      ) : null}

      {busy.execute ? (
        <div className="flex items-center justify-center gap-3 rounded-xl border border-line bg-surface py-14">
          <Spinner size={26} />
          <div>
            <p className="text-sm font-medium text-fg">Fitting transformations…</p>
            <p className="text-xs text-muted">Splitting, fitting on train rows and transforming.</p>
          </div>
        </div>
      ) : null}

      {execution ? (
        <div className="space-y-5">
          {/* ---------------- quality delta ---------------- */}
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatTile
              label="Rows"
              value={`${formatNumber(metrics.rows_before)} → ${formatNumber(metrics.rows_after)}`}
              sublabel={`${formatNumber(metrics.dropped_duplicates)} duplicates · ${formatNumber(metrics.dropped_missing_target)} unlabelled · ${formatNumber(metrics.dropped_outlier_rows)} outlier rows`}
              icon={Scissors}
              tone={metrics.rows_after < metrics.rows_before ? 'warning' : 'success'}
            />
            <StatTile
              label="Missing cells"
              value={`${formatNumber(metrics.missing_before)} → ${formatNumber(metrics.missing_after)}`}
              sublabel={`${formatPercent(metrics.missing_pct_after, 3)} remaining`}
              icon={Table2}
              tone={metrics.missing_after === 0 ? 'success' : 'warning'}
            />
            <StatTile
              label="Completeness"
              value={formatPercent(metrics.completeness_after, 2)}
              sublabel={`was ${formatPercent(metrics.completeness_before, 2)}`}
              icon={CheckCircle2}
              tone="success"
            />
            <StatTile
              label="Duplicates"
              value={`${formatNumber(metrics.duplicates_before)} → ${formatNumber(metrics.duplicates_after)}`}
              sublabel="exact copy rows"
              icon={FileSpreadsheet}
              tone={metrics.duplicates_after === 0 ? 'success' : 'warning'}
            />
          </div>

          <div className="grid gap-5 xl:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
            <Card className="animate-fade-up">
              <CardHeader>
                <div>
                  <CardTitle>Data quality — before vs after</CardTitle>
                  <CardDescription>
                    Measured on the exported file against the originally uploaded one
                  </CardDescription>
                </div>
              </CardHeader>
              <CardContent>
                <Table>
                  <Thead>
                    <Tr>
                      <Th>Metric</Th>
                      <Th>Before</Th>
                      <Th>After</Th>
                      <Th>Change</Th>
                    </Tr>
                  </Thead>
                  <Tbody>
                    {qualityRows.map((row) => (
                      <Tr key={row.key}>
                        <Td className="font-medium text-fg">{row.label}</Td>
                        <Td className="tabular-nums text-muted">
                          {row.percent ? formatPercent(row.before, 3) : formatNumber(row.before)}
                        </Td>
                        <Td className="tabular-nums text-fg">
                          {row.percent ? formatPercent(row.after, 3) : formatNumber(row.after)}
                        </Td>
                        <Td>
                          <Delta
                            before={row.before}
                            after={row.after}
                            digits={row.digits}
                            unit={row.unit || ''}
                            inverse={Boolean(row.inverse)}
                          />
                        </Td>
                      </Tr>
                    ))}
                  </Tbody>
                </Table>
              </CardContent>
            </Card>

            <div className="space-y-4">
              <Card className="animate-fade-up" style={{ animationDelay: '60ms' }}>
                <CardHeader>
                  <div>
                    <CardTitle className="flex items-center gap-2">
                      <ShieldCheck className="h-4 w-4 text-success" aria-hidden="true" />
                      Leakage-safe split
                    </CardTitle>
                    <CardDescription>
                      All statistics fitted on training rows only
                    </CardDescription>
                  </div>
                  <Badge variant="success">{split.strategy}</Badge>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="grid grid-cols-3 gap-2 text-center">
                    {[
                      ['Training (fit)', split.train_rows],
                      ['Held out', split.test_rows],
                      ['Actually fitted', split.fit_rows],
                    ].map(([label, value]) => (
                      <div key={label} className="rounded-lg border border-line bg-surface-2/70 px-2 py-2.5">
                        <p className="text-[10px] uppercase tracking-wide text-faint">{label}</p>
                        <p className="mt-1 text-base font-semibold tabular-nums text-fg">
                          {formatNumber(value)}
                        </p>
                      </div>
                    ))}
                  </div>
                  <Callout tone="info">{split.note}</Callout>
                  {execution.warnings?.length ? (
                    <div className="space-y-1.5">
                      {execution.warnings.map((warning) => (
                        <Callout key={warning} tone="warning" className="py-2">
                          {plainText(warning)}
                        </Callout>
                      ))}
                    </div>
                  ) : null}
                </CardContent>
              </Card>
            </div>
          </div>

          {/* ---------------- confusion matrix ---------------- */}
          <ConfusionMatrixCard />

          {/* ---------------- applied transformations ---------------- */}
          <Card className="animate-fade-up">
            <CardHeader>
              <div>
                <CardTitle>Applied transformations</CardTitle>
                <CardDescription>
                  What happened to every feature — with the parameters actually used
                </CardDescription>
              </div>
              <Badge variant="brand">{execution.applied.length} features</Badge>
            </CardHeader>
            <CardContent>
              <Table>
                <Thead>
                  <Tr>
                    <Th>Feature</Th>
                    <Th>Type</Th>
                    <Th>Action</Th>
                    <Th>Status</Th>
                    <Th>Pipeline steps</Th>
                    <Th>Rationale</Th>
                  </Tr>
                </Thead>
                <Tbody>
                  {execution.applied.map((item) => {
                    const meta = statusMeta(item.status);
                    return (
                      <Tr key={item.feature}>
                        <Td className="font-medium text-fg">{item.feature}</Td>
                        <Td>
                          <span className="text-[11px] capitalize text-muted">{item.kind}</span>
                        </Td>
                        <Td>{item.label}</Td>
                        <Td>
                          <span
                            className={cn(
                              'inline-flex items-center gap-1.5 rounded px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset',
                              meta.className,
                            )}
                          >
                            <span className={cn('h-1.5 w-1.5 rounded-full', meta.dot)} aria-hidden="true" />
                            {meta.label}
                          </span>
                        </Td>
                        <Td>
                          {item.step_labels?.length ? (
                            <span className="flex flex-wrap items-center gap-1">
                              {item.step_labels.map((label, index) => (
                                <span key={`${label}-${index}`} className="flex items-center gap-1">
                                  {index > 0 ? <span className="text-[10px] text-faint">→</span> : null}
                                  <span className="rounded bg-surface-2 px-1.5 py-0.5 text-[10px] text-muted ring-1 ring-inset ring-line">
                                    {label}
                                  </span>
                                </span>
                              ))}
                            </span>
                          ) : (
                            <span className="text-[11px] text-faint">no column change</span>
                          )}
                        </Td>
                        <Td>
                          <span
                            className="block max-w-[280px] truncate text-[11px] text-muted"
                            title={item.rationale || ''}
                          >
                            {item.rationale || '—'}
                          </span>
                        </Td>
                      </Tr>
                    );
                  })}
                </Tbody>
              </Table>
            </CardContent>
          </Card>

          {/* ---------------- downloads ---------------- */}
          <Card className="animate-fade-up">
            <CardHeader>
              <div>
                <CardTitle className="flex items-center gap-2">
                  <Download className="h-4 w-4 text-brand-400" aria-hidden="true" />
                  Export
                </CardTitle>
                <CardDescription>
                  {dataset?.filename} · {formatNumber(execution.rows_out)} rows ×{' '}
                  {formatNumber(execution.columns_out)} columns ·{' '}
                  {formatBytes((dataset?.memory_mb || 0) * 1048576)} in memory
                </CardDescription>
              </div>
              <Badge variant="success">ready</Badge>
            </CardHeader>
            <CardContent className="space-y-4">
              {downloadButtons}
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-surface-2/60 px-4 py-3">
                <p className="text-[11px] leading-relaxed text-muted">
                  The report is generated on demand and includes the feature grid, statistical
                  metrics, anomalies with justification, applied transformations, the
                  before/after scorecard and the confusion matrix.
                </p>
                <div className="flex gap-2">
                  <Button
                    variant="success"
                    onClick={downloadReport}
                    loading={Boolean(busy.report)}
                  >
                    <FileText className="h-4 w-4" aria-hidden="true" />
                    Download report
                  </Button>
                  <Button onClick={() => downloadClean('csv')} loading={Boolean(busy.download)}>
                    <Download className="h-4 w-4" aria-hidden="true" />
                    Download clean CSV
                  </Button>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      ) : null}

      {/* ---------------- confirm reset ---------------- */}
      <Modal
        open={confirmReset}
        onClose={() => setConfirmReset(false)}
        title="Start over?"
        description="This releases the dataset from server memory and clears the local session."
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirmReset(false)}>
              Cancel
            </Button>
            <Button variant="danger" onClick={handleReset} loading={Boolean(busy.close)}>
              <RotateCcw className="h-4 w-4" aria-hidden="true" />
              Delete session & restart
            </Button>
          </>
        }
      >
        <p className="text-sm leading-relaxed text-muted">
          Uploaded data, configuration, cleaning decisions and the execution result will be removed.
          You can always re-upload the file — nothing is stored on disk in the meantime.
        </p>
      </Modal>
    </div>
  );
}
