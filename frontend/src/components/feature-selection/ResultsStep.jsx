import { useMemo } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Info,
  AlertTriangle,
  ListChecks,
  XCircle,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Callout } from '../ui/Feedback';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../ui/Card';
import { EmptyState } from '../ui/EmptyState';
import { StatTile } from '../ui/StatTile';
import { Table, Tbody, Td, Th, Thead, Tr } from '../ui/Table';
import { formatDecimal, formatDuration, formatNumber, kindMeta, truncate } from '../../lib/format';
import { cn } from '../../lib/cn';

// Chart palette: kept features glow in the success green, dropped ones recede
// into neutral slate so the eye lands on the survivors instantly.
const KEPT_COLOR = 'var(--chart-2)';
const DROPPED_COLOR = '#64748b';

const axisTickProps = { fill: 'rgb(var(--muted))', fontSize: 10 };

function ScoreTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  return (
    <div className="max-w-sm rounded-lg border border-line bg-surface px-3 py-2 shadow-lg">
      <p className="flex items-center gap-2 text-[11px] font-semibold text-fg">
        {row.feature}
        <span className={row.kept ? 'text-success' : 'text-faint'}>
          {row.kept ? 'kept' : 'dropped'}
        </span>
      </p>
      <p className="mt-0.5 text-[11px] tabular-nums text-muted">
        score = {formatDecimal(row.score, 4)}
        {row.metric ? ` · ${row.metric}` : ''}
      </p>
      {row.detail ? (
        <p className="mt-1 max-w-xs text-[10px] leading-relaxed text-faint">{row.detail}</p>
      ) : null}
    </div>
  );
}

/**
 * Horizontal bar chart of every scored feature — the visual heart of the
 * module. Rank 1 sits at the top (the data is reversed because Recharts
 * renders the first category at the bottom of a vertical layout).
 */
function ImportanceChart({ rows, method, selectionMode, threshold }) {
  // Filter/embedded scores are bounded [0, 1]; wrapper scores are raw metric
  // deltas and may be negative, so their axis stays auto-scaled.
  const bounded = method !== 'wrapper';
  const chartData = [...rows].reverse();
  const height = Math.max(240, rows.length * 30 + 56);

  return (
    <div style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart
          data={chartData}
          layout="vertical"
          margin={{ top: 4, right: 16, bottom: 4, left: 8 }}
        >
          <CartesianGrid
            stroke="rgb(var(--grid-line) / 0.22)"
            strokeDasharray="3 3"
            horizontal={false}
          />
          <XAxis
            type="number"
            domain={bounded ? [0, 1] : ['auto', 'auto']}
            tick={axisTickProps}
            tickLine={false}
            axisLine={false}
          />
          <YAxis
            type="category"
            dataKey="feature"
            tick={{ ...axisTickProps, fontSize: 10 }}
            tickLine={false}
            axisLine={false}
            width={116}
            tickFormatter={(value) => truncate(String(value), 18)}
          />
          <Tooltip cursor={{ fill: 'rgb(var(--surface-3) / 0.55)' }} content={<ScoreTooltip />} />
          {bounded && selectionMode === 'threshold' && threshold !== null && threshold !== undefined ? (
            <ReferenceLine
              x={threshold}
              stroke="rgb(var(--warning))"
              strokeDasharray="4 3"
              label={{
                value: `threshold ${Number(threshold).toFixed(2)}`,
                position: 'top',
                fill: 'rgb(var(--warning))',
                fontSize: 10,
              }}
            />
          ) : null}
          <Bar dataKey="score" radius={[0, 3, 3, 0]} maxBarSize={22}>
            {chartData.map((row) => (
              <Cell
                key={row.feature}
                fill={row.kept ? KEPT_COLOR : DROPPED_COLOR}
                fillOpacity={row.kept ? 1 : 0.75}
              />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/**
 * Wrapper-only trajectory: the validation metric after every accepted step,
 * with the null-model baseline as the reference line — you can literally see
 * the greedy search plateau.
 */
function HistoryChart({ history, metric, baseline }) {
  const data = (history || []).map((entry) => ({
    step: entry.step,
    value: entry.value,
    n: entry.n_features,
    action: entry.action,
    feature: entry.feature,
  }));

  return (
    <div className="h-56 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 16, bottom: 4, left: -8 }}>
          <CartesianGrid stroke="rgb(var(--grid-line) / 0.22)" strokeDasharray="3 3" vertical={false} />
          <XAxis
            dataKey="step"
            tick={axisTickProps}
            tickLine={false}
            axisLine={false}
            label={{ value: 'search step', position: 'insideBottomRight', offset: -4, fontSize: 10, fill: 'rgb(var(--faint))' }}
          />
          <YAxis tick={axisTickProps} tickLine={false} axisLine={false} width={54} />
          <Tooltip
            cursor={{ stroke: 'rgb(var(--border-strong))' }}
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const row = payload[0].payload;
              return (
                <div className="rounded-lg border border-line bg-surface px-3 py-2 shadow-lg">
                  <p className="text-[11px] font-semibold text-fg">
                    step {row.step} · {row.n} features
                  </p>
                  <p className="mt-0.5 text-[11px] text-muted">
                    {metric} = {formatDecimal(row.value, 4)}
                  </p>
                  <p className="mt-0.5 text-[10px] text-faint">
                    {row.action}
                    {row.feature ? ` · ${row.feature}` : ''}
                  </p>
                </div>
              );
            }}
          />
          {baseline !== null && baseline !== undefined ? (
            <ReferenceLine
              y={baseline}
              stroke="rgb(var(--faint))"
              strokeDasharray="4 4"
              label={{
                value: 'null-model baseline',
                position: 'insideTopRight',
                fontSize: 10,
                fill: 'rgb(var(--faint))',
              }}
            />
          ) : null}
          <Line
            type="monotone"
            dataKey="value"
            stroke="var(--chart-1)"
            strokeWidth={2}
            dot={{ r: 3, fill: 'var(--chart-1)' }}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Kept / dropped pill — clicking it flips the feature's fate by hand. */
function StatusToggle({ kept, onClick }) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={kept ? 'Click to drop this feature' : 'Click to keep this feature'}
      className={cn(
        'inline-flex items-center gap-1.5 rounded px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset transition-colors',
        kept
          ? 'bg-success/15 text-success ring-success/30 hover:bg-success/25'
          : 'bg-surface-2 text-faint ring-line hover:bg-surface-3 hover:text-muted',
      )}
    >
      {kept ? (
        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
      ) : (
        <XCircle className="h-3 w-3" aria-hidden="true" />
      )}
      {kept ? 'Kept' : 'Dropped'}
    </button>
  );
}

/**
 * Wizard step 3 — the importance charts plus the full ranking table.
 *
 * Everything here is read-only *except* the status pills: flipping one edits
 * the local keep-set, which the Export step then applies. That keeps the
 * server payload (the "official" run) intact while still letting the user
 * override individual calls.
 */
export function ResultsStep({ result, keptSet, onToggle, onBack, onContinue }) {
  const summary = result.summary || {};
  const eligible = useMemo(
    () => (result.features || []).filter((row) => row.eligible),
    [result.features],
  );
  const excluded = useMemo(
    () => (result.features || []).filter((row) => !row.eligible),
    [result.features],
  );
  const keptCount = eligible.filter((row) => keptSet.has(row.feature)).length;

  if (!eligible.length) {
    return (
      <EmptyState
        icon={ListChecks}
        title="Nothing to show"
        description="The run produced no scored features — go back and pick another target or method."
        action={
          <Button variant="secondary" onClick={onBack}>
            Back to method
          </Button>
        }
      />
    );
  }

  return (
    <div className="space-y-5">
      {/* ---------------- summary tiles ---------------- */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile
          label="Kept"
          value={formatNumber(keptCount)}
          sublabel={`of ${formatNumber(summary.features_scored)} scored`}
          icon={CheckCircle2}
          tone="success"
        />
        <StatTile
          label="Dropped"
          value={formatNumber(eligible.length - keptCount)}
          sublabel="below the keep rule"
          icon={XCircle}
          tone={eligible.length - keptCount > 0 ? 'warning' : 'default'}
        />
        <StatTile
          label="Unscorable"
          value={formatNumber(summary.features_excluded || 0)}
          sublabel="datetime · text · ID"
          icon={Info}
          tone="info"
        />
        <StatTile
          label="Rows scored"
          value={formatNumber(summary.rows_scored)}
          sublabel={`ran in ${formatDuration(result.elapsed_ms)}`}
          icon={ListChecks}
          tone="brand"
        />
      </div>

      {/* ---------------- warnings & semantics ---------------- */}
      {result.warnings?.length ? (
        <div className="space-y-2">
          {result.warnings.map((warning) => (
            <Callout key={warning} tone="warning" icon={AlertTriangle} className="py-2">
              {warning}
            </Callout>
          ))}
        </div>
      ) : null}
      {result.score_semantics ? (
        <Callout tone="info" className="py-2">
          <strong className="text-fg">How to read the score:</strong> {result.score_semantics}
          {result.strategy ? ` Strategy: ${result.strategy}.` : ''}
          {result.model ? ` Model: ${result.model}.` : ''}
          {result.metric ? ` Metric: ${result.metric}.` : ''}
        </Callout>
      ) : null}

      <div className="grid gap-5 xl:grid-cols-[minmax(0, 1.35fr)_minmax(0, 1fr)]">
        {/* ---------------- score chart ---------------- */}
        <Card className="animate-fade-up">
          <CardHeader>
            <div>
              <CardTitle>Feature scores</CardTitle>
              <CardDescription>
                Rank {formatNumber(1)}–{formatNumber(eligible.length)} · click a status pill in the
                table to override a decision
              </CardDescription>
            </div>
            <div className="flex items-center gap-3 text-[11px] text-faint">
              <span className="flex items-center gap-1.5">
                <span
                  className="h-2.5 w-4 rounded-sm"
                  style={{ background: KEPT_COLOR }}
                  aria-hidden="true"
                />
                kept
              </span>
              <span className="flex items-center gap-1.5">
                <span
                  className="h-2.5 w-4 rounded-sm"
                  style={{ background: DROPPED_COLOR }}
                  aria-hidden="true"
                />
                dropped
              </span>
            </div>
          </CardHeader>
          <CardContent>
            <ImportanceChart
              rows={eligible}
              method={result.method}
              selectionMode={summary.selection_mode}
              threshold={summary.threshold}
            />
          </CardContent>
        </Card>

        {/* ---------------- wrapper trajectory / method facts ---------------- */}
        <Card className="animate-fade-up" style={{ animationDelay: '60ms' }}>
          <CardHeader>
            <div>
              <CardTitle>
                {result.method === 'wrapper' ? 'Search trajectory' : 'Run details'}
              </CardTitle>
              <CardDescription>
                {result.method === 'wrapper'
                  ? `${result.strategy} · ${result.metric} after every accepted step`
                  : `${result.method} · ${result.model || result.metrics_used?.join(' · ') || ''}`}
              </CardDescription>
            </div>
            {result.evaluations ? (
              <Badge variant="violet">{formatNumber(result.evaluations)} model fits</Badge>
            ) : null}
          </CardHeader>
          <CardContent>
            {result.method === 'wrapper' && result.history?.length ? (
              <HistoryChart
                history={result.history}
                metric={result.metric}
                baseline={result.baseline_value}
              />
            ) : (
              <div className="space-y-3">
                <div className="grid grid-cols-2 gap-2 text-center">
                  {[
                    ['Scored features', summary.features_scored],
                    ['Selection', summary.selection_mode],
                    ['Threshold', summary.threshold ?? '—'],
                    ['Top K', summary.top_k ?? '—'],
                  ].map(([label, value]) => (
                    <div
                      key={label}
                      className="rounded-lg border border-line bg-surface-2/70 px-2 py-2.5"
                    >
                      <p className="text-[10px] uppercase tracking-wide text-faint">{label}</p>
                      <p className="mt-1 truncate text-sm font-semibold tabular-nums text-fg">
                        {typeof value === 'number' ? formatNumber(value) : value}
                      </p>
                    </div>
                  ))}
                </div>
                {result.method === 'wrapper' ? (
                  <p className="text-[11px] leading-relaxed text-muted">
                    Final {result.metric}:{' '}
                    <span className="font-semibold tabular-nums text-fg">
                      {formatDecimal(result.final_value, 4)}
                    </span>{' '}
                    vs null-model baseline{' '}
                    <span className="font-semibold tabular-nums text-fg">
                      {formatDecimal(result.baseline_value, 4)}
                    </span>
                    .
                  </p>
                ) : (
                  <p className="text-[11px] leading-relaxed text-muted">
                    {result.params?.metric && result.method === 'filter'
                      ? `Requested metric: ${result.params.metric} · `
                      : ''}
                    {summary.selection_mode === 'topk'
                      ? `kept the top ${summary.top_k} by score.`
                      : `kept every feature scoring ≥ ${Number(summary.threshold ?? 0).toFixed(2)}.`}
                  </p>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* ---------------- ranking table ---------------- */}
      <Card className="animate-fade-up">
        <CardHeader>
          <div>
            <CardTitle>Full ranking</CardTitle>
            <CardDescription>
              {eligible.length} scored · {excluded.length} excluded — click a status to override
            </CardDescription>
          </div>
          <Badge variant="brand">
            {keptCount} / {eligible.length} kept
          </Badge>
        </CardHeader>
        <CardContent>
          <Table>
            <Thead>
              <Tr>
                <Th className="w-14">Rank</Th>
                <Th>Feature</Th>
                <Th>Type</Th>
                <Th>Metric</Th>
                <Th className="text-right">Score</Th>
                <Th>Status</Th>
                <Th>Detail</Th>
              </Tr>
            </Thead>
            <Tbody>
              {eligible.map((row) => {
                const kindInfo = kindMeta(row.kind);
                const kept = keptSet.has(row.feature);
                return (
                  <Tr key={row.feature}>
                    <Td className="tabular-nums text-faint">{row.rank ?? '—'}</Td>
                    <Td className="font-medium text-fg">{row.feature}</Td>
                    <Td>
                      <span className={cn('rounded px-2 py-0.5 text-[11px] ring-1 ring-inset', kindInfo.className)}>
                        {kindInfo.label}
                      </span>
                    </Td>
                    <Td className="text-[11px] text-muted">{row.metric}</Td>
                    <Td className="text-right font-semibold tabular-nums text-fg">
                      {formatDecimal(row.score, 4)}
                    </Td>
                    <Td>
                      <StatusToggle kept={kept} onClick={() => onToggle(row.feature)} />
                    </Td>
                    <Td>
                      <span
                        className="block max-w-[340px] truncate text-[11px] text-muted"
                        title={row.detail || ''}
                      >
                        {row.detail || '—'}
                      </span>
                    </Td>
                  </Tr>
                );
              })}
              {excluded.map((row) => (
                <Tr key={row.feature} className="opacity-70">
                  <Td className="text-faint">—</Td>
                  <Td className="font-medium text-muted">{row.feature}</Td>
                  <Td>
                    <span className={cn('rounded px-2 py-0.5 text-[11px] ring-1 ring-inset', kindMeta(row.kind).className)}>
                      {kindMeta(row.kind).label}
                    </span>
                  </Td>
                  <Td className="text-[11px] text-faint">n/a</Td>
                  <Td className="text-right text-faint">—</Td>
                  <Td>
                    <span className="inline-flex items-center gap-1.5 rounded bg-surface-2 px-2 py-0.5 text-[11px] font-semibold text-faint ring-1 ring-inset ring-line">
                      <Info className="h-3 w-3" aria-hidden="true" />
                      Excluded
                    </span>
                  </Td>
                  <Td>
                    <span className="block max-w-[340px] truncate text-[11px] text-faint" title={row.detail || ''}>
                      {row.detail || '—'}
                    </span>
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        </CardContent>
      </Card>

      {/* ---------------- actions ---------------- */}
      <div className="flex items-center justify-between gap-3">
        <Button variant="ghost" onClick={onBack}>
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Adjust parameters
        </Button>
        <Button onClick={onContinue} disabled={keptCount === 0}>
          Review & export
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Button>
      </div>
      {keptCount === 0 ? (
        <Callout tone="warning">
          Every feature is currently dropped — lower the threshold (or raise top-K) on the
          previous step before exporting.
        </Callout>
      ) : null}
    </div>
  );
}
