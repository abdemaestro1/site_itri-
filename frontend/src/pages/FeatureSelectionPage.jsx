import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { BarChart3, Download, SlidersHorizontal, Target } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../store/AppContext';
import { PageHeader } from '../components/layout/PageHeader';
import { Button } from '../components/ui/Button';
import { Callout } from '../components/ui/Feedback';
import { WizardSteps } from '../components/feature-selection/WizardSteps';
import { TargetStep } from '../components/feature-selection/TargetStep';
import { MethodStep } from '../components/feature-selection/MethodStep';
import { ResultsStep } from '../components/feature-selection/ResultsStep';
import { ExportStep } from '../components/feature-selection/ExportStep';

/** The four wizard screens, in order. */
const STEPS = [
  { key: 'target', label: 'Target', icon: Target },
  { key: 'method', label: 'Method & params', icon: SlidersHorizontal },
  { key: 'results', label: 'Results', icon: BarChart3 },
  { key: 'export', label: 'Export', icon: Download },
];

/**
 * Server-side defaults for each parameter block — mirrors
 * `FilterParams` / `WrapperParams` / `EmbeddedParams` in schemas.py so a
 * fresh wizard state always produces a valid request body.
 */
const DEFAULT_PARAM_SETS = {
  filter: { metric: 'auto', selection: 'threshold', threshold: 0.05, top_k: 10 },
  wrapper: {
    strategy: 'forward',
    metric: 'accuracy',
    estimator: 'random_forest',
    n_features: 10,
    min_improvement: 0.001,
    max_steps: 40,
  },
  embedded: { estimator: 'random_forest', selection: 'threshold', threshold: 0.02, top_k: 10 },
};

/**
 * Feature selection (step 4) — a four-step wizard:
 *
 *   1. Target      pick Y and sanity-check its distribution / suggested task
 *   2. Method      filter · wrapper · embedded + their parameters, then run
 *   3. Results     importance charts, search trajectory, full ranking table
 *   4. Export      final column list, apply, download the pruned CSV / XLSX
 *
 * The last run and the applied keep-list live in the global context (they
 * persist server-side too), so a page reload restores the wizard exactly
 * where it was — including hand-toggled overrides, which are re-applied on
 * the Export step.
 */
export function FeatureSelectionPage() {
  const navigate = useNavigate();
  const {
    dataset,
    config,
    featureSelection,
    selectedFeatures,
    featureMeta,
    loadFeatureMeta,
    runFeatureSelection,
    applyFeatureSelection,
    downloadFeatureSelected,
    busy,
  } = useApp();

  const excludedNames = useMemo(
    () => (featureSelection?.excluded || []).map((entry) => entry.feature),
    [featureSelection],
  );

  /* ---------------------------------------------------------------- */
  /* Wizard state — initialised from the restored session              */
  /* ---------------------------------------------------------------- */
  const [step, setStep] = useState(() =>
    selectedFeatures ? 3 : featureSelection ? 2 : 0,
  );
  const [target, setTarget] = useState(
    () => featureSelection?.target || config?.target || '',
  );
  const [task, setTask] = useState('auto');
  const [method, setMethod] = useState(() => featureSelection?.method || 'filter');
  const [paramSets, setParamSets] = useState(() => {
    const sets = {
      filter: { ...DEFAULT_PARAM_SETS.filter },
      wrapper: { ...DEFAULT_PARAM_SETS.wrapper },
      embedded: { ...DEFAULT_PARAM_SETS.embedded },
    };
    // A restored run carries the exact parameters it used — show them back.
    if (featureSelection?.method && featureSelection?.params) {
      sets[featureSelection.method] = {
        ...sets[featureSelection.method],
        ...featureSelection.params,
      };
    }
    return sets;
  });
  const [keptSet, setKeptSet] = useState(() => {
    // Prefer the *applied* keep-list on restore: it may contain hand-toggled
    // overrides that differ from the raw run payload.
    if (selectedFeatures && featureSelection) {
      const excludedSet = new Set(excludedNames);
      const appliedFeatures = selectedFeatures.filter((name) => !excludedSet.has(name));
      if (appliedFeatures.length) return new Set(appliedFeatures);
    }
    return new Set(featureSelection?.kept || []);
  });
  const [includeUnscorable, setIncludeUnscorable] = useState(() =>
    selectedFeatures
      ? selectedFeatures.some((name) => excludedNames.includes(name))
      : false,
  );

  // Guards the "fresh run resets the wizard" effect below: on mount the ref
  // already holds the restored result, so restore-state is never clobbered.
  const lastRunRef = useRef(featureSelection);

  /* ---------------------------------------------------------------- */
  /* Derived values                                                    */
  /* ---------------------------------------------------------------- */
  // Effective task: an explicit choice wins, otherwise the server's
  // suggestion for the current target (same rule as the Import page).
  const effectiveTask =
    task === 'auto'
      ? featureMeta?.target?.suggested_task || config?.task || 'classification'
      : task;

  // A run made for a different target must not be reachable — the scores
  // would silently describe another variable.
  const stale = Boolean(featureSelection && featureSelection.target !== target);
  const maxReached = stale ? 1 : featureSelection ? 3 : target ? 1 : 0;

  /* ---------------------------------------------------------------- */
  /* Effects                                                           */
  /* ---------------------------------------------------------------- */

  // Refresh the target preview whenever the selection changes.
  useEffect(() => {
    if (target) loadFeatureMeta(target);
  }, [target, loadFeatureMeta]);

  // A *new* run replaces the previous keep-set (the server clears the
  // applied list with it). The ref guard keeps this from firing on mount —
  // otherwise a restored, hand-toggled selection would be overwritten by the
  // raw run payload the moment the page opens.
  useEffect(() => {
    if (featureSelection === lastRunRef.current) return;
    lastRunRef.current = featureSelection;
    setKeptSet(new Set(featureSelection?.kept || []));
    setIncludeUnscorable(false);
  }, [featureSelection]);

  // The wrapper metric list is task-dependent — auto-correct stale choices
  // when the task flips (e.g. Auto re-resolves to regression).
  useEffect(() => {
    setParamSets((current) => {
      const metric = current.wrapper.metric;
      if (effectiveTask === 'regression' && ['accuracy', 'f1', 'f2'].includes(metric)) {
        return { ...current, wrapper: { ...current.wrapper, metric: 'r2' } };
      }
      if (effectiveTask === 'classification' && ['r2', 'rmse'].includes(metric)) {
        return { ...current, wrapper: { ...current.wrapper, metric: 'accuracy' } };
      }
      return current;
    });
  }, [effectiveTask]);

  // Never sit on a stale result screen.
  useEffect(() => {
    if (stale && step > 1) setStep(1);
  }, [stale, step]);

  /* ---------------------------------------------------------------- */
  /* Handlers                                                          */
  /* ---------------------------------------------------------------- */
  const handleTargetChange = useCallback((value) => {
    setTarget(value);
    // Changing Y invalidates the wizard progress past step 1.
    setStep(1);
  }, []);

  const handleRun = useCallback(async () => {
    const payload = {
      target,
      task,
      method,
      [method]: paramSets[method],
    };
    const result = await runFeatureSelection(payload);
    if (result) setStep(2);
  }, [target, task, method, paramSets, runFeatureSelection]);

  const handleToggle = useCallback((feature) => {
    setKeptSet((current) => {
      const next = new Set(current);
      if (next.has(feature)) next.delete(feature);
      else next.add(feature);
      return next;
    });
  }, []);

  const handleApply = useCallback(
    async (features) => {
      if (!features?.length) return null;
      return applyFeatureSelection(features);
    },
    [applyFeatureSelection],
  );

  const handleDownload = useCallback(
    (format) => downloadFeatureSelected(format),
    [downloadFeatureSelected],
  );

  const updateParams = useCallback(
    (next) => setParamSets((current) => ({ ...current, [method]: next })),
    [method],
  );

  /* ---------------------------------------------------------------- */
  /* Render                                                            */
  /* ---------------------------------------------------------------- */
  // Safety net: never render a screen whose prerequisites vanished
  // (e.g. a session restored without a result).
  const safeStep = step > 1 && !featureSelection ? 0 : step;

  return (
    <div className="mx-auto max-w-[1400px]">
      <PageHeader
        eyebrow="Step 4 of 5"
        title="Feature selection"
        description="Score every column against the target with the three foundational families — filter, wrapper and embedded — then export the pruned dataset with only the features that matter."
        actions={
          <Button variant="ghost" onClick={() => navigate('/preprocessing')}>
            Back to cleaning
          </Button>
        }
      />

      <WizardSteps steps={STEPS} current={safeStep} maxReached={maxReached} onSelect={setStep} />

      {stale ? (
        <Callout tone="warning" className="mb-5">
          The target changed after the last run — the previous scores describe{' '}
          <strong>{featureSelection?.target}</strong>. Run the selection again to score{' '}
          <strong>{target}</strong>.
        </Callout>
      ) : null}

      {safeStep === 0 ? (
        <TargetStep
          dataset={dataset}
          config={config}
          target={target}
          task={task}
          meta={featureMeta}
          loading={Boolean(busy.fsMeta)}
          onTargetChange={handleTargetChange}
          onTaskChange={setTask}
          onContinue={() => setStep(1)}
        />
      ) : null}

      {safeStep === 1 ? (
        <MethodStep
          method={method}
          params={paramSets[method]}
          task={effectiveTask}
          onMethodChange={setMethod}
          onParamsChange={updateParams}
          onBack={() => setStep(0)}
          onRun={handleRun}
          running={Boolean(busy.fsRun)}
        />
      ) : null}

      {safeStep === 2 && featureSelection ? (
        <ResultsStep
          result={featureSelection}
          keptSet={keptSet}
          onToggle={handleToggle}
          onBack={() => setStep(1)}
          onContinue={() => setStep(3)}
        />
      ) : null}

      {safeStep === 3 && featureSelection ? (
        <ExportStep
          result={featureSelection}
          keptSet={keptSet}
          excluded={featureSelection.excluded || []}
          includeUnscorable={includeUnscorable}
          applied={selectedFeatures}
          onToggleInclude={setIncludeUnscorable}
          onToggle={handleToggle}
          onApply={handleApply}
          onBack={() => setStep(2)}
          onDownload={handleDownload}
          busy={busy}
        />
      ) : null}
    </div>
  );
}
