import { ArrowRight, BarChart3, Info, Target } from 'lucide-react';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Callout } from '../ui/Feedback';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../ui/Card';
import { Label, Select } from '../ui/Field';
import { SegmentedControl } from '../ui/SegmentedControl';
import { Spinner } from '../ui/Spinner';
import { formatNumber, formatPercent, kindMeta } from '../../lib/format';

/**
 * Wizard step 1 — pick the target variable (Y) the selection should explain.
 *
 * The right-hand preview comes from the `feature-selection/meta` endpoint and
 * shows exactly what the server "sees": the suggested task (same rule the
 * Import page uses), the class balance for classification targets, or the
 * numeric summary for regression targets. Sanity-checking Y *before* running
 * a model is the cheapest way to avoid nonsense selections.
 */
export function TargetStep({
  dataset,
  config,
  target,
  task,
  meta,
  loading,
  onTargetChange,
  onTaskChange,
  onContinue,
}) {
  const kinds = dataset?.column_kinds || {};
  const preview = meta?.target || null;
  const suggested = preview?.suggested_task || config?.task || 'classification';
  const kind = target ? kinds[target] : null;
  const kindInfo = kind ? kindMeta(kind) : null;

  return (
    <div className="grid gap-5 xl:grid-cols-[minmax(0, 1fr)_minmax(0, 1fr)]">
      {/* ---------------- selector ---------------- */}
      <Card className="animate-fade-up">
        <CardHeader>
          <div>
            <CardTitle className="flex items-center gap-2">
              <Target className="h-4 w-4 text-brand-400" aria-hidden="true" />
              Choose the target variable
            </CardTitle>
            <CardDescription>
              Every candidate column is scored against this variable — the target itself is
              never scored and is always re-added to the export.
            </CardDescription>
          </div>
          {kindInfo ? <Badge variant="outline">{kindInfo.label}</Badge> : null}
        </CardHeader>
        <CardContent className="space-y-4">
          <div>
            <Label htmlFor="fs-target" hint={`${dataset?.column_names?.length || 0} columns`}>
              Target column (Y)
            </Label>
            <Select
              id="fs-target"
              value={target}
              onChange={(event) => onTargetChange(event.target.value)}
            >
              <option value="">— select a column —</option>
              {(dataset?.column_names || []).map((name) => (
                <option key={name} value={name}>
                  {name} · {kinds[name] || 'unknown'}
                </option>
              ))}
            </Select>
          </div>

          <div>
            <Label hint="same rule as the Import page">Task</Label>
            <SegmentedControl
              ariaLabel="Task type"
              value={task}
              onChange={onTaskChange}
              options={[
                { value: 'auto', label: `Auto (${suggested})` },
                { value: 'classification', label: 'Classification' },
                { value: 'regression', label: 'Regression' },
              ]}
            />
            <p className="mt-1.5 text-[11px] leading-relaxed text-faint">
              Auto treats a numeric target with more than 20 distinct values as continuous
              (regression) and everything else as labels.
            </p>
          </div>

          <Callout tone="info" icon={Info}>
            Feature selection answers one question: <em>which columns help predict Y?</em>{' '}
            Columns that cannot be scored (datetime, free text, row IDs) are reported as
            excluded rather than silently ranked low.
          </Callout>

          <div className="flex justify-end">
            <Button onClick={onContinue} disabled={!target}>
              Choose method
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* ---------------- target preview ---------------- */}
      <Card className="animate-fade-up" style={{ animationDelay: '60ms' }}>
        <CardHeader>
          <div>
            <CardTitle>Target preview</CardTitle>
            <CardDescription>
              Loaded from the server for the selected column — class balance or numeric summary
            </CardDescription>
          </div>
          {loading ? <Spinner size={16} /> : null}
        </CardHeader>
        <CardContent>
          {!target ? (
            <div className="flex h-full min-h-[220px] flex-col items-center justify-center gap-2 text-center">
              <BarChart3 className="h-8 w-8 text-faint" aria-hidden="true" />
              <p className="text-sm font-medium text-fg">No target selected</p>
              <p className="max-w-xs text-xs text-muted">
                Pick a column on the left to preview its distribution and the suggested task.
              </p>
            </div>
          ) : !preview && loading ? (
            <div className="flex min-h-[220px] items-center justify-center">
              <Spinner size={22} />
            </div>
          ) : preview ? (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="brand">{preview.target}</Badge>
                <Badge variant="outline">{preview.kind}</Badge>
                <Badge variant={preview.suggested_task === 'regression' ? 'info' : 'success'}>
                  suggested: {preview.suggested_task}
                </Badge>
                <span className="text-[11px] tabular-nums text-faint">
                  {formatNumber(preview.nunique)} distinct · {formatNumber(preview.missing)} missing
                </span>
              </div>

              {preview.classes ? (
                <div className="space-y-2">
                  <p className="label-caps text-faint">Class distribution (top 10)</p>
                  {preview.classes.map((entry) => (
                    <div key={String(entry.label)} className="flex items-center gap-3">
                      <span
                        className="w-28 shrink-0 truncate text-xs text-fg"
                        title={String(entry.label)}
                      >
                        {String(entry.label)}
                      </span>
                      <span className="h-2 flex-1 overflow-hidden rounded-full bg-surface-3">
                        <span
                          className="block h-full rounded-full"
                          style={{
                            width: `${Math.max(2, entry.pct)}%`,
                            background: 'var(--chart-2)',
                          }}
                          aria-hidden="true"
                        />
                      </span>
                      <span className="w-24 shrink-0 text-right text-[11px] tabular-nums text-muted">
                        {formatNumber(entry.count)} · {formatPercent(entry.pct, 1)}
                      </span>
                    </div>
                  ))}
                  {preview.nunique > preview.classes.length ? (
                    <p className="text-[11px] text-faint">
                      …and {formatNumber(preview.nunique - preview.classes.length)} more classes
                    </p>
                  ) : null}
                </div>
              ) : null}

              {preview.stats ? (
                <div>
                  <p className="label-caps mb-2 text-faint">Numeric summary</p>
                  <div className="grid grid-cols-3 gap-2">
                    {[
                      ['Min', preview.stats.min],
                      ['Max', preview.stats.max],
                      ['Mean', preview.stats.mean],
                      ['Median', preview.stats.median],
                      ['Std dev', preview.stats.std],
                      ['Rows', preview.rows],
                    ].map(([label, value]) => (
                      <div
                        key={label}
                        className="rounded-lg border border-line bg-surface-2/70 px-2.5 py-2"
                      >
                        <p className="text-[10px] uppercase tracking-wide text-faint">{label}</p>
                        <p className="mt-0.5 truncate text-sm font-semibold tabular-nums text-fg">
                          {typeof value === 'number' ? formatNumber(Math.round(value * 1000) / 1000) : value}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}

              {preview.suggested_task === 'classification' && preview.classes?.length === 1 ? (
                <Callout tone="warning">
                  The target has a single class — a selection run will be rejected until the
                  target has at least two classes.
                </Callout>
              ) : null}
            </div>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}
