import { useEffect, useRef } from 'react';
import { CheckCircle2, Layers, ShieldCheck, XCircle } from 'lucide-react';
import { useApp } from '../../store/AppContext';
import { Badge } from '../ui/Badge';
import { Switch } from '../ui/Switch';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../ui/Card';
import { formatNumber } from '../../lib/format';
import { cn } from '../../lib/cn';

/**
 * Class-balancing (SMOTE) control for the Preprocessing hub.
 *
 * Shows the class distribution *before* anything runs, lets the user enable
 * SMOTE with a target minority/majority ratio and a k-neighbour slider, and
 * renders the before/after statistics once the pipeline has executed.
 *
 * The card renders nothing until the backend confirms eligibility
 * (supervised + classification + at least two classes).
 */

// Fixed palette so a class keeps the same colour between the "before" and
// "after" bars (both arrays are sorted by descending count).
const SEGMENT_COLORS = [
  'bg-brand',
  'bg-warning',
  'bg-success',
  'bg-danger',
  'bg-sky-500',
  'bg-violet-500',
];

function classKey(label) {
  return `cls-${String(label)}`;
}

/** Horizontal stacked bar + legend for a class distribution. */
function DistributionBar({ classes }) {
  const total = classes.reduce((sum, entry) => sum + entry.count, 0) || 1;
  return (
    <div>
      <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-surface-2 ring-1 ring-inset ring-line">
        {classes.map((entry, index) => (
          <div
            key={classKey(entry.label)}
            title={`${entry.label}: ${entry.count} (${entry.pct}%)`}
            className={cn('h-full', SEGMENT_COLORS[index % SEGMENT_COLORS.length])}
            style={{ width: `${(entry.count / total) * 100}%` }}
          />
        ))}
      </div>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
        {classes.map((entry, index) => (
          <span
            key={classKey(entry.label)}
            className="inline-flex items-center gap-1.5 text-[11px] text-muted"
          >
            <span
              className={cn(
                'h-2 w-2 shrink-0 rounded-full',
                SEGMENT_COLORS[index % SEGMENT_COLORS.length],
              )}
            />
            <span className="font-semibold text-fg">{String(entry.label)}</span>
            <span className="tabular-nums">
              {formatNumber(entry.count)} ({entry.pct}%)
            </span>
          </span>
        ))}
      </div>
    </div>
  );
}

function SliderValue({ children }) {
  return (
    <span className="rounded bg-surface-2 px-1.5 py-0.5 text-[11px] font-semibold tabular-nums text-brand-400 ring-1 ring-inset ring-line">
      {children}
    </span>
  );
}

export function BalancingCard() {
  const { imbalance, loadImbalance, balancing, updateBalancing, execution, busy } = useApp();
  const loadingRef = useRef(false);

  useEffect(() => {
    if (imbalance || loadingRef.current) return;
    loadingRef.current = true;
    loadImbalance().finally(() => {
      loadingRef.current = false;
    });
  }, [imbalance, loadImbalance]);

  // Only supervised classification targets with ≥ 2 classes are eligible.
  if (!imbalance || !imbalance.eligible) return null;

  const smote = execution?.smote;
  const ratio =
    balancing.sampling_strategy === 'auto'
      ? 1
      : Math.min(1, Math.max(0.1, Number(balancing.sampling_strategy)));
  const maxK = Math.max(1, Math.min(50, imbalance.max_k_neighbors || 5));
  const kValue = Math.min(balancing.k_neighbors, maxK);
  const datasetBefore = (smote?.dataset_before || []).reduce((sum, c) => sum + c.count, 0);
  const datasetAfter = (smote?.dataset_after || []).reduce((sum, c) => sum + c.count, 0);

  return (
    <Card className="animate-fade-up">
      <CardHeader>
        <div>
          <CardTitle className="flex items-center gap-2">
            <Layers className="h-4 w-4 text-brand-400" aria-hidden="true" />
            Class balancing · SMOTE
          </CardTitle>
          <CardDescription>
            Synthetic Minority Over-sampling for imbalanced classification targets
          </CardDescription>
        </div>
        <Badge variant={imbalance.imbalanced ? 'warning' : 'success'}>
          {imbalance.imbalanced ? 'Imbalanced' : 'Balanced'}
        </Badge>
      </CardHeader>

      <CardContent className="space-y-4">
        {/* ---------------- current distribution (before) ---------------- */}
        <div className="rounded-lg border border-line bg-surface-2/60 p-3">
          <div className="mb-2 flex items-center justify-between gap-2">
            <p className="label-caps">Current class distribution</p>
            <span className="text-[11px] tabular-nums text-muted">
              minority/majority = {imbalance.imbalance_ratio}
            </span>
          </div>
          <DistributionBar classes={imbalance.classes} />
          <p className="mt-2 text-[11px] leading-relaxed text-muted">{imbalance.reason}</p>
        </div>

        {/* ---------------- toggle ---------------- */}
        <Switch
          id="smote-toggle"
          checked={balancing.enabled}
          onChange={(next) => updateBalancing({ enabled: next })}
          disabled={Boolean(busy.execute)}
          label="Apply SMOTE when executing"
          description="Adds synthetic minority rows to the training split so the exported dataset is class-balanced."
        />

        {/* ---------------- configuration ---------------- */}
        {balancing.enabled ? (
          <div className="space-y-4 rounded-lg border border-brand/30 bg-brand/5 p-3">
            {/* target ratio */}
            <div>
              <div className="flex items-center justify-between gap-2">
                <label htmlFor="smote-ratio" className="text-xs font-medium text-fg">
                  Target minority / majority ratio
                </label>
                <SliderValue>
                  {ratio.toFixed(1)} → {Math.round(ratio * 100)}%
                </SliderValue>
              </div>
              <input
                id="smote-ratio"
                type="range"
                min={0.1}
                max={1}
                step={0.1}
                value={ratio}
                disabled={Boolean(busy.execute)}
                onChange={(event) =>
                  updateBalancing({ sampling_strategy: Number(event.target.value) })
                }
                className="mt-2 h-1.5 w-full cursor-pointer appearance-none rounded-full bg-surface-2 accent-brand"
              />
              <div className="mt-1 flex justify-between text-[10px] text-faint">
                <span>0.1 · keep it mostly natural</span>
                <span>1.0 · fully balanced</span>
              </div>
            </div>

            {/* k neighbours */}
            <div>
              <div className="flex items-center justify-between gap-2">
                <label htmlFor="smote-k" className="text-xs font-medium text-fg">
                  k-neighbours (interpolation depth)
                </label>
                <SliderValue>{kValue}</SliderValue>
              </div>
              <input
                id="smote-k"
                type="range"
                min={1}
                max={maxK}
                step={1}
                value={kValue}
                disabled={Boolean(busy.execute)}
                onChange={(event) => updateBalancing({ k_neighbors: Number(event.target.value) })}
                className="mt-2 h-1.5 w-full cursor-pointer appearance-none rounded-full bg-surface-2 accent-brand"
              />
              <p className="mt-1 text-[10px] text-faint">
                Capped at {maxK}: the smallest class holds {imbalance.minority.count} row
                {imbalance.minority.count === 1 ? '' : 's'}.
              </p>
            </div>

            {/* leakage contract */}
            <p className="flex items-start gap-1.5 text-[11px] leading-relaxed text-muted">
              <ShieldCheck
                className="mt-px h-3.5 w-3.5 shrink-0 text-success"
                aria-hidden="true"
              />
              <span>
                Leakage-safe: neighbours come only from the training split — held-out rows never
                contribute. Synthetic rows are appended at the end of the export and flagged in{' '}
                <code className="rounded bg-surface-2 px-1 py-px font-mono text-[10px] text-fg">
                  {smote?.marker_column || 'is_synthetic'}
                </code>
                .
              </span>
            </p>
          </div>
        ) : null}

        {/* ---------------- result (after execution) ---------------- */}
        {smote && smote.applied ? (
          <div className="space-y-3 rounded-lg border border-success/30 bg-success/5 p-3">
            <div className="flex flex-wrap items-center gap-2">
              <CheckCircle2 className="h-4 w-4 text-success" aria-hidden="true" />
              <p className="text-xs font-semibold text-fg">
                SMOTE applied — {formatNumber(smote.synthetic_rows)} synthetic rows (
                {smote.method})
              </p>
              <Badge variant="success">train split only</Badge>
            </div>

            <div>
              <p className="label-caps mb-2">Training split · after SMOTE</p>
              <DistributionBar classes={smote.classes_after} />
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div className="rounded bg-surface-2/70 px-2.5 py-2">
                <p className="label-caps">Before (train)</p>
                <p className="mt-1 text-[11px] tabular-nums text-fg">
                  {smote.classes_before
                    .map((entry) => `${entry.label}: ${formatNumber(entry.count)}`)
                    .join(' · ')}
                </p>
              </div>
              <div className="rounded bg-surface-2/70 px-2.5 py-2">
                <p className="label-caps">After (train)</p>
                <p className="mt-1 text-[11px] tabular-nums text-fg">
                  {smote.classes_after
                    .map((entry) => `${entry.label}: ${formatNumber(entry.count)}`)
                    .join(' · ')}
                </p>
              </div>
            </div>

            <p className="text-[11px] text-muted">
              k={smote.k_neighbors_used} · ratio target {String(smote.sampling_strategy)} · dataset{' '}
              {formatNumber(datasetBefore)} → {formatNumber(datasetAfter)} rows
              {smote.notes?.length ? (
                <span className="block pt-1 text-[10px] text-faint">
                  {smote.notes.join(' ')}
                </span>
              ) : null}
            </p>
          </div>
        ) : null}

        {smote && !smote.applied ? (
          <div className="flex items-start gap-2 rounded-lg border border-line bg-surface-2/60 p-3 text-[11px] text-muted">
            <XCircle className="mt-px h-3.5 w-3.5 shrink-0 text-faint" aria-hidden="true" />
            <span>SMOTE was not applied — {smote.reason || 'nothing to synthesise'}.</span>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
