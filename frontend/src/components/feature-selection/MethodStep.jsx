import { useState } from 'react';
import {
  ArrowLeft,
  Filter,
  ListOrdered,
  PlayCircle,
  Sparkles,
  Info,
} from 'lucide-react';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Callout } from '../ui/Feedback';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../ui/Card';
import { Input, Label, Select } from '../ui/Field';
import { SegmentedControl } from '../ui/SegmentedControl';
import { cn } from '../../lib/cn';

/**
 * The three foundational families, in textbook order.
 * Each card explains what the method does *and* what its score means —
 * the user should never have to guess what the bar chart is showing.
 */
const METHODS = [
  {
    value: 'filter',
    label: 'Filter',
    icon: Filter,
    blurb:
      'Score every column with a statistical test, independently of any model. Fast, univariate, one pass.',
    score: 'Score = relevance in [0, 1]: |Pearson r|, Cramér’s V (χ²) or normalised mutual information.',
  },
  {
    value: 'wrapper',
    label: 'Wrapper',
    icon: ListOrdered,
    blurb:
      'Train models on candidate subsets and keep the features that actually improve held-out performance.',
    score: 'Score = observed effect on the validation metric (gain / removal delta / model weight).',
  },
  {
    value: 'embedded',
    label: 'Embedded',
    icon: Sparkles,
    blurb:
      'Train once with a regularised or tree-based model and read the importances it learned while fitting.',
    score: 'Score = share of the total model weight (impurity importance or |standardised coefficient|).',
  },
];

const TASK_METRICS = {
  classification: ['accuracy', 'f1', 'f2'],
  regression: ['r2', 'rmse'],
};

const METRIC_LABELS = {
  auto: 'Auto (Pearson · χ² · MI by column type)',
  pearson: 'Pearson r (linear)',
  chi2: 'Chi-square (Cramér’s V)',
  mutual_info: 'Mutual information (any dependence)',
  accuracy: 'Accuracy',
  f1: 'Macro F1',
  f2: 'Macro F2 (recall-weighted)',
  r2: 'R² (variance explained)',
  rmse: 'RMSE (lower is better)',
};

/**
 * Slider for the [0, 1] keep-threshold. A range input keeps the interaction
 * playful (drag = instant feedback) while the numeric readout stays precise.
 */
function ThresholdSlider({ id, value, onChange, hint }) {
  return (
    <div>
      <Label htmlFor={id} hint={`current: ${Number(value).toFixed(2)}`}>
        {hint}
      </Label>
      <div className="flex items-center gap-3">
        <input
          id={id}
          type="range"
          min="0"
          max="1"
          step="0.01"
          value={value}
          onChange={(event) => onChange(Number(event.target.value))}
          className="h-2 w-full cursor-pointer appearance-none rounded-full bg-surface-3 accent-brand"
        />
        <span className="w-14 shrink-0 rounded-md border border-line bg-surface-2 px-2 py-1 text-center text-xs font-semibold tabular-nums text-fg">
          {Number(value).toFixed(2)}
        </span>
      </div>
      <p className="mt-1 text-[11px] text-faint">{hint}</p>
    </div>
  );
}

/** Integer input that never emits NaN / floats (the API validates ints strictly). */
function IntInput({ id, label, value, onChange, min = 1, max = 10000, hint }) {
  return (
    <div>
      <Label htmlFor={id} hint={hint}>
        {label}
      </Label>
      <Input
        id={id}
        type="number"
        min={min}
        max={max}
        step={1}
        value={value}
        onChange={(event) => {
          const parsed = Number(event.target.value);
          // Ignore intermediate states (empty / partial input) so the state
          // always holds a valid integer for the strict Pydantic model.
          if (Number.isFinite(parsed)) {
            onChange(Math.min(max, Math.max(min, Math.round(parsed))));
          }
        }}
      />
    </div>
  );
}

/**
 * Wizard step 2 — choose the family and tune its parameters, then run.
 *
 * The parameter blocks mirror the backend schema one-to-one
 * (`FilterParams` / `WrapperParams` / `EmbeddedParams`), so what you see
 * here is exactly what gets POSTed.
 */
export function MethodStep({
  method,
  params,
  task,
  onMethodChange,
  onParamsChange,
  onBack,
  onRun,
  running,
}) {
  const [showScoreHelp, setShowScoreHelp] = useState(false);
  const active = METHODS.find((entry) => entry.value === method) || METHODS[0];
  const Icon = active.icon;

  const update = (patch) => onParamsChange({ ...params, ...patch });

  const metricOptions =
    (TASK_METRICS[task] || TASK_METRICS.classification).map((value) => ({
      value,
      label: METRIC_LABELS[value],
    }));

  return (
    <div className="space-y-5">
      {/* ---------------- family picker ---------------- */}
      <div className="grid gap-3 md:grid-cols-3">
        {METHODS.map((entry) => {
          const MethodIcon = entry.icon;
          const selected = entry.value === method;
          return (
            <button
              key={entry.value}
              type="button"
              onClick={() => onMethodChange(entry.value)}
              className={cn(
                'rounded-xl border p-4 text-left transition-all',
                selected
                  ? 'border-brand/60 bg-brand/10 ring-1 ring-inset ring-brand/40'
                  : 'border-line bg-surface hover:border-line-strong hover:bg-surface-2',
              )}
            >
              <span className="flex items-center gap-2">
                <span
                  className={cn(
                    'flex h-8 w-8 items-center justify-center rounded-lg ring-1 ring-inset',
                    selected
                      ? 'bg-brand/20 text-brand-400 ring-brand/40'
                      : 'bg-surface-2 text-faint ring-line',
                  )}
                >
                  <MethodIcon className="h-4 w-4" aria-hidden="true" />
                </span>
                <span className="text-sm font-semibold text-fg">{entry.label}</span>
                {selected ? (
                  <Badge variant="brand" className="ml-auto">
                    selected
                  </Badge>
                ) : null}
              </span>
              <span className="mt-2 block text-[11px] leading-relaxed text-muted">
                {entry.blurb}
              </span>
            </button>
          );
        })}
      </div>

      {/* ---------------- parameters ---------------- */}
      <Card className="animate-fade-up">
        <CardHeader>
          <div>
            <CardTitle className="flex items-center gap-2">
              <Icon className="h-4 w-4 text-brand-400" aria-hidden="true" />
              {active.label} parameters
            </CardTitle>
            <CardDescription>{active.score}</CardDescription>
          </div>
          <button
            type="button"
            onClick={() => setShowScoreHelp((value) => !value)}
            className="flex items-center gap-1.5 rounded-md px-2 py-1 text-[11px] text-muted transition-colors hover:bg-surface-2 hover:text-fg"
          >
            <Info className="h-3.5 w-3.5" aria-hidden="true" />
            {showScoreHelp ? 'Hide details' : 'What do scores mean?'}
          </button>
        </CardHeader>
        <CardContent className="space-y-4">
          {showScoreHelp ? (
            <Callout tone="info">
              All three families normalise to <strong>[0, 1]</strong> so one threshold works
              everywhere — except wrapper methods, whose score is the raw change in the chosen
              validation metric (positive = helped). Kept features are coloured green in the
              chart; dropped ones stay slate grey. Scores are comparable within a method, not
              across methods.
            </Callout>
          ) : null}

          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {/* ----- filter parameters ----- */}
            {method === 'filter' ? (
              <>
                <div>
                  <Label hint="per column type when Auto">Metric</Label>
                  <Select
                    value={params.metric}
                    onChange={(event) => update({ metric: event.target.value })}
                  >
                    {['auto', 'pearson', 'chi2', 'mutual_info'].map((value) => (
                      <option key={value} value={value}>
                        {METRIC_LABELS[value]}
                      </option>
                    ))}
                  </Select>
                  <p className="mt-1 text-[11px] text-faint">
                    Auto: numeric → Pearson, categorical → χ², regression targets fall back to
                    mutual information.
                  </p>
                </div>

                <div>
                  <Label>Keep rule</Label>
                  <SegmentedControl
                    ariaLabel="Keep rule"
                    value={params.selection}
                    onChange={(value) => update({ selection: value })}
                    options={[
                      { value: 'threshold', label: 'Threshold' },
                      { value: 'topk', label: 'Top K' },
                    ]}
                  />
                </div>

                {params.selection === 'threshold' ? (
                  <ThresholdSlider
                    id="fs-threshold"
                    value={params.threshold}
                    onChange={(value) => update({ threshold: value })}
                    hint="Keep features scoring at or above this relevance"
                  />
                ) : (
                  <IntInput
                    id="fs-topk"
                    label="Keep the top K features"
                    value={params.top_k}
                    onChange={(value) => update({ top_k: value })}
                    hint="Ranked by score, ties broken by name"
                  />
                )}
              </>
            ) : null}

            {/* ----- wrapper parameters ----- */}
            {method === 'wrapper' ? (
              <>
                <div>
                  <Label>Strategy</Label>
                  <Select
                    value={params.strategy}
                    onChange={(event) => update({ strategy: event.target.value })}
                  >
                    <option value="forward">Forward selection (greedy add)</option>
                    <option value="backward">Backward elimination (greedy drop)</option>
                    <option value="rfe">RFE (prune lowest weight, retrain)</option>
                  </Select>
                </div>

                <div>
                  <Label hint={task === 'regression' ? 'regression' : 'classification'}>
                    Evaluation metric
                  </Label>
                  <Select
                    value={metricOptions.some((option) => option.value === params.metric)
                      ? params.metric
                      : metricOptions[0].value}
                    onChange={(event) => update({ metric: event.target.value })}
                  >
                    {metricOptions.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </Select>
                </div>

                <div>
                  <Label>Search model</Label>
                  <Select
                    value={params.estimator}
                    onChange={(event) => update({ estimator: event.target.value })}
                  >
                    <option value="random_forest">Random Forest (non-linear, slower)</option>
                    <option value="linear">Linear / logistic (fast)</option>
                  </Select>
                </div>

                <IntInput
                  id="fs-k"
                  label="Target K (number of features)"
                  value={params.n_features}
                  onChange={(value) => update({ n_features: value })}
                  hint="Forward stops here · backward/RFE prune down to here"
                />

                <div>
                  <Label hint="plateau tolerance">Min improvement</Label>
                  <Input
                    type="number"
                    min="0"
                    step="0.001"
                    value={params.min_improvement}
                    onChange={(event) => {
                      const parsed = Number(event.target.value);
                      if (Number.isFinite(parsed) && parsed >= 0) {
                        update({ min_improvement: parsed });
                      }
                    }}
                  />
                  <p className="mt-1 text-[11px] text-faint">
                    Minimum validation gain required to add (forward) / maximum loss tolerated
                    when dropping (backward).
                  </p>
                </div>

                <IntInput
                  id="fs-steps"
                  label="Max search steps"
                  value={params.max_steps}
                  onChange={(value) => update({ max_steps: value })}
                  min={1}
                  max={200}
                  hint="Hard budget on greedy iterations"
                />
              </>
            ) : null}

            {/* ----- embedded parameters ----- */}
            {method === 'embedded' ? (
              <>
                <div>
                  <Label>Model</Label>
                  <Select
                    value={params.estimator}
                    onChange={(event) => update({ estimator: event.target.value })}
                  >
                    <option value="random_forest">Random Forest (impurity importance)</option>
                    <option value="lasso">Lasso (L1 — shrinks noise to 0)</option>
                    <option value="ridge">Ridge (L2 — spread weights)</option>
                  </Select>
                </div>

                <div>
                  <Label>Keep rule</Label>
                  <SegmentedControl
                    ariaLabel="Keep rule"
                    value={params.selection}
                    onChange={(value) => update({ selection: value })}
                    options={[
                      { value: 'threshold', label: 'Threshold' },
                      { value: 'topk', label: 'Top K' },
                    ]}
                  />
                </div>

                {params.selection === 'threshold' ? (
                  <ThresholdSlider
                    id="fs-embedded-threshold"
                    value={params.threshold}
                    onChange={(value) => update({ threshold: value })}
                    hint="Minimum share of total model weight"
                  />
                ) : (
                  <IntInput
                    id="fs-embedded-topk"
                    label="Keep the top K features"
                    value={params.top_k}
                    onChange={(value) => update({ top_k: value })}
                    hint="Ranked by relative importance"
                  />
                )}
              </>
            ) : null}
          </div>
        </CardContent>
      </Card>

      {/* ---------------- actions ---------------- */}
      <div className="flex items-center justify-between gap-3">
        <Button variant="ghost" onClick={onBack}>
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to target
        </Button>
        <Button size="lg" onClick={onRun} loading={running}>
          <PlayCircle className="h-4 w-4" aria-hidden="true" />
          Run selection
        </Button>
      </div>
    </div>
  );
}
