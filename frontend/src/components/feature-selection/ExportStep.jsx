import { useMemo } from 'react';
import {
  ArrowLeft,
  CheckCircle2,
  Columns3,
  Download,
  FileSpreadsheet,
  Info,
  Table2,
  XCircle,
} from 'lucide-react';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Callout } from '../ui/Feedback';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../ui/Card';
import { StatTile } from '../ui/StatTile';
import { Switch } from '../ui/Switch';
import { formatNumber, kindMeta } from '../../lib/format';
import { cn } from '../../lib/cn';

/** One column chip — click to move it between kept and dropped. */
function ColumnChip({ name, kind, kept, onClick }) {
  const info = kind ? kindMeta(kind) : null;
  return (
    <button
      type="button"
      onClick={onClick}
      title={kept ? 'Click to drop' : 'Click to keep'}
      className={cn(
        'inline-flex max-w-full items-center gap-1.5 rounded-md px-2 py-1 text-[11px] font-medium ring-1 ring-inset transition-colors',
        kept
          ? 'bg-success/15 text-success ring-success/30 hover:bg-success/25'
          : 'bg-surface-2 text-faint ring-line hover:bg-surface-3 hover:text-muted',
      )}
    >
      <span className="truncate">{name}</span>
      {info ? (
        <span className="shrink-0 text-[9px] uppercase tracking-wide opacity-70">
          {info.label}
        </span>
      ) : null}
    </button>
  );
}

/**
 * Wizard step 4 — final column list, apply, download.
 *
 * The export is **standalone**: it prunes the original uploaded table down to
 * the kept features + target and downloads it. It does not touch the cleaning
 * pipeline — you can run both and download whichever artefact you need.
 */
export function ExportStep({
  result,
  keptSet,
  excluded,
  includeUnscorable,
  applied,
  onToggleInclude,
  onToggle,
  onApply,
  onBack,
  onDownload,
  busy,
}) {
  const summary = result.summary || {};
  const eligible = useMemo(
    () => (result.features || []).filter((row) => row.eligible),
    [result.features],
  );

  const keptRows = eligible.filter((row) => keptSet.has(row.feature));
  const droppedRows = eligible.filter((row) => !keptSet.has(row.feature));

  // The exact column list the download will contain: kept features (+ the
  // optionally included unscorable ones) + the target, in original order.
  const exportNames = useMemo(() => {
    const chosen = new Set([...keptSet, ...(includeUnscorable ? excluded.map((row) => row.feature) : [])]);
    return (result.features || [])
      .map((row) => row.feature)
      .filter((name) => chosen.has(name));
  }, [result.features, keptSet, excluded, includeUnscorable]);

  const columnsOut = exportNames.length + 1; // + target
  const appliedList = applied || [];
  // "Dirty" = the chips on screen no longer match what the server stored —
  // compare as sets (the server re-orders columns itself).
  const appliedSet = new Set(appliedList);
  const dirty =
    !applied ||
    appliedList.length !== exportNames.length ||
    exportNames.some((name) => !appliedSet.has(name));

  return (
    <div className="space-y-5">
      {/* ---------------- summary tiles ---------------- */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile
          label="Export columns"
          value={formatNumber(columnsOut)}
          sublabel={`${formatNumber(exportNames.length)} features + target`}
          icon={Columns3}
          tone="brand"
        />
        <StatTile
          label="Rows"
          value={formatNumber(summary.rows_labelled)}
          sublabel="original row order preserved"
          icon={Table2}
          tone="default"
        />
        <StatTile
          label="Dropped features"
          value={formatNumber(droppedRows.length)}
          sublabel="scored but not kept"
          icon={XCircle}
          tone={droppedRows.length ? 'warning' : 'success'}
        />
        <StatTile
          label="Applied"
          value={applied ? 'Yes' : 'No'}
          sublabel={applied ? `${formatNumber(appliedList.length)} columns stored` : 'apply to enable download'}
          icon={CheckCircle2}
          tone={applied && !dirty ? 'success' : 'warning'}
        />
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0, 1fr)_minmax(0, 1fr)]">
        {/* ---------------- final column list ---------------- */}
        <Card className="animate-fade-up">
          <CardHeader>
            <div>
              <CardTitle>Final column list</CardTitle>
              <CardDescription>
                Click any chip to move it — green ships, grey stays behind
              </CardDescription>
            </div>
            <Badge variant="success">{keptRows.length} kept</Badge>
          </CardHeader>
          <CardContent className="space-y-4">
            <div>
              <p className="label-caps mb-2 text-faint">Exported features</p>
              <div className="flex flex-wrap gap-1.5">
                {keptRows.length ? (
                  keptRows.map((row) => (
                    <ColumnChip
                      key={row.feature}
                      name={row.feature}
                      kind={row.kind}
                      kept
                      onClick={() => onToggle(row.feature)}
                    />
                  ))
                ) : (
                  <span className="text-xs text-faint">none — go back and keep at least one</span>
                )}
              </div>
            </div>

            <div>
              <p className="label-caps mb-2 text-faint">Dropped by the score</p>
              <div className="flex flex-wrap gap-1.5">
                {droppedRows.length ? (
                  droppedRows.map((row) => (
                    <ColumnChip
                      key={row.feature}
                      name={row.feature}
                      kind={row.kind}
                      kept={false}
                      onClick={() => onToggle(row.feature)}
                    />
                  ))
                ) : (
                  <span className="text-xs text-faint">nothing dropped</span>
                )}
              </div>
            </div>

            {excluded.length ? (
              <div className="rounded-lg border border-line bg-surface-2/60 p-3">
                <Switch
                  id="fs-include-unscorable"
                  checked={includeUnscorable}
                  onChange={onToggleInclude}
                  label={`Include ${excluded.length} unscorable column(s)`}
                  description={`These could not be scored (${excluded
                    .slice(0, 3)
                    .map((row) => `${row.feature} — ${row.kind}`)
                    .join(' · ')}${excluded.length > 3 ? ' …' : ''}). Off by default: they were not ranked by the method.`}
                />
              </div>
            ) : null}
          </CardContent>
        </Card>

        {/* ---------------- apply & download ---------------- */}
        <Card className="animate-fade-up" style={{ animationDelay: '60ms' }}>
          <CardHeader>
            <div>
              <CardTitle className="flex items-center gap-2">
                <Download className="h-4 w-4 text-brand-400" aria-hidden="true" />
                Apply & download
              </CardTitle>
              <CardDescription>
                The target <span className="font-medium text-fg">{result.target}</span> is always
                included automatically
              </CardDescription>
            </div>
            {applied && !dirty ? (
              <Badge variant="success">applied</Badge>
            ) : applied && dirty ? (
              <Badge variant="warning">changed since apply</Badge>
            ) : (
              <Badge variant="outline">pending</Badge>
            )}
          </CardHeader>
          <CardContent className="space-y-4">
            <Callout tone="info" icon={Info}>
              This export prunes the <strong>original uploaded table</strong> to the selected
              columns — independent of the Cleaning Hub pipeline. Download it for modelling, or
              run the pipeline on the Cleaning Hub for the fully imputed / encoded version.
            </Callout>

            <div className="rounded-lg border border-line bg-surface-2/60 px-3 py-2.5">
              <p className="label-caps text-faint">Will download</p>
              <p className="mt-1 text-xs leading-relaxed text-muted">
                <span className="font-semibold text-fg">{formatNumber(columnsOut)}</span> columns{' '}
                ({exportNames.length} selected features + target) ×{' '}
                <span className="font-semibold text-fg">
                  {formatNumber(summary.rows_labelled)}
                </span>{' '}
                rows
              </p>
              <p className="mt-1 truncate text-[11px] text-faint" title={exportNames.join(', ')}>
                {exportNames.join(', ')}
                {exportNames.length ? ' +' : ''} {result.target}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button onClick={() => onApply(exportNames)} loading={Boolean(busy.fsApply)}>
                <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                {applied ? 'Re-apply selection' : 'Apply selection'}
              </Button>
              <Button
                variant="success"
                disabled={!applied || dirty}
                loading={Boolean(busy.fsDownload)}
                onClick={() => onDownload('csv')}
                title={!applied ? 'Apply the selection first' : dirty ? 'Re-apply to refresh' : ''}
              >
                <Table2 className="h-4 w-4" aria-hidden="true" />
                Download CSV
              </Button>
              <Button
                variant="secondary"
                disabled={!applied || dirty}
                loading={Boolean(busy.fsDownload)}
                onClick={() => onDownload('xlsx')}
                title={!applied ? 'Apply the selection first' : dirty ? 'Re-apply to refresh' : ''}
              >
                <FileSpreadsheet className="h-4 w-4" aria-hidden="true" />
                Download XLSX
              </Button>
            </div>

            {applied && dirty ? (
              <Callout tone="warning">
                The keep-list changed after the last apply — press{' '}
                <strong>Re-apply selection</strong> so the download matches what you see.
              </Callout>
            ) : null}

            {applied && !dirty ? (
              <div className="rounded-lg border border-success/30 bg-success/10 px-3 py-2.5">
                <p className="flex items-center gap-2 text-xs font-semibold text-success">
                  <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                  Selection applied server-side
                </p>
                <p className="mt-1 text-[11px] text-muted">
                  {appliedList.length} feature column(s) + target are ready. The state survives a
                  page reload.
                </p>
              </div>
            ) : null}
          </CardContent>
        </Card>
      </div>

      <div className="flex items-center justify-between gap-3">
        <Button variant="ghost" onClick={onBack}>
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to results
        </Button>
        <span className="hidden text-[11px] text-faint sm:block">
          finished in {formatNumber(result.elapsed_ms)} ms · {result.method} · {result.task}
        </span>
      </div>
    </div>
  );
}
