import { useMemo } from 'react';
import { ChevronDown, ChevronRight, CircleCheck, RotateCcw, Sparkles, Wand2 } from 'lucide-react';
import { useApp } from '../../store/AppContext';
import { cn } from '../../lib/cn';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Input, Label, Select } from '../ui/Field';
import { kindMeta, severityMeta, statusMeta, healthMeta, formatDecimal, plainText } from '../../lib/format';

/** Decide whether the current choice still equals the engine's recommendation. */
function resolveStatus(action, params, recommendation) {
  if (action === 'none') return 'bypassed';
  if (action === 'drop') return 'dropped';
  if (action !== recommendation.action) return 'custom';
  const matches = Object.entries(recommendation.params || {}).every(
    ([key, value]) => String(params?.[key]) === String(value),
  );
  return matches ? 'recommended' : 'custom';
}

function ParamControl({ name, spec, value, onChange }) {
  const current = value ?? spec.default;

  if (spec.type === 'select') {
    return (
      <div className="space-y-1.5">
        <Label htmlFor={`param-${name}`}>{spec.label}</Label>
        <Select id={`param-${name}`} value={String(current)} onChange={(event) => onChange(name, event.target.value)}>
          {spec.options.map((option) => (
            <option key={String(option.value)} value={String(option.value)}>
              {option.label}
            </option>
          ))}
        </Select>
      </div>
    );
  }

  if (spec.type === 'number') {
    return (
      <div className="space-y-1.5">
        <Label htmlFor={`param-${name}`}>{spec.label}</Label>
        <Input
          id={`param-${name}`}
          type="number"
          min={spec.min}
          max={spec.max}
          value={current}
          onChange={(event) => onChange(name, Number(event.target.value))}
        />
      </div>
    );
  }

  if (spec.type === 'multiselect') {
    const selected = Array.isArray(current) ? current : [];
    return (
      <div className="space-y-1.5">
        <Label>{spec.label}</Label>
        <div className="flex flex-wrap gap-1.5">
          {spec.options.map((option) => {
            const active = selected.includes(option.value);
            return (
              <button
                key={String(option.value)}
                type="button"
                onClick={() =>
                  onChange(
                    name,
                    active
                      ? selected.filter((item) => item !== option.value)
                      : [...selected, option.value],
                  )
                }
                className={cn(
                  'rounded-md px-2 py-1.5 text-[11px] font-medium transition-colors ring-1 ring-inset',
                  active
                    ? 'bg-brand/15 text-brand-400 ring-brand/40'
                    : 'bg-surface-2 text-muted ring-line hover:text-fg',
                )}
              >
                {option.label}
              </button>
            );
          })}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-1.5">
      <Label htmlFor={`param-${name}`}>{spec.label}</Label>
      <Input
        id={`param-${name}`}
        value={String(current)}
        onChange={(event) => onChange(name, event.target.value)}
      />
      {spec.hint ? <p className="text-[10px] text-faint">{spec.hint}</p> : null}
    </div>
  );
}

function StatsStrip({ feature }) {
  const { kind, stats } = feature;
  if (kind === 'numeric') {
    return (
      <div className="flex flex-wrap gap-x-5 gap-y-1.5 text-[11px]">
        {[
          ['mean', formatDecimal(stats.mean)],
          ['median', formatDecimal(stats.median)],
          ['std', formatDecimal(stats.std)],
          ['min', formatDecimal(stats.min)],
          ['max', formatDecimal(stats.max)],
          ['missing', `${stats.missing} (${stats.missing_pct}%)`],
          ['outliers', `${stats.outliers} (${stats.outliers_pct}%)`],
        ].map(([label, value]) => (
          <span key={label} className="text-muted">
            {label} <strong className="font-semibold tabular-nums text-fg">{value}</strong>
          </span>
        ))}
      </div>
    );
  }
  if (kind === 'datetime') {
    return (
      <div className="flex flex-wrap gap-x-5 gap-y-1.5 text-[11px]">
        <span className="text-muted">
          range <strong className="font-semibold text-fg">{String(stats.min || '—').slice(0, 10)}</strong>
          {' → '}
          <strong className="font-semibold text-fg">{String(stats.max || '—').slice(0, 10)}</strong>
        </span>
        <span className="text-muted">
          missing <strong className="font-semibold tabular-nums text-fg">{stats.missing}</strong>
        </span>
        <span className="text-muted">
          distinct <strong className="font-semibold tabular-nums text-fg">{stats.unique}</strong>
        </span>
      </div>
    );
  }
  return (
    <div className="flex flex-wrap gap-x-5 gap-y-1.5 text-[11px]">
      <span className="text-muted">
        categories <strong className="font-semibold tabular-nums text-fg">{stats.unique}</strong>
      </span>
      <span className="text-muted">
        top <strong className="font-semibold text-fg">{stats.top ?? '—'}</strong> (
        {stats.top_pct ?? 0}%)
      </span>
      <span className="text-muted">
        rare levels <strong className="font-semibold tabular-nums text-fg">{stats.rare_categories ?? 0}</strong>
      </span>
      <span className="text-muted">
        missing <strong className="font-semibold tabular-nums text-fg">{stats.missing}</strong>
      </span>
    </div>
  );
}

/**
 * One feature = one card: statistical diagnosis on the left, the recommended
 * action + overrides on the right. Changing the action recompiles the step
 * list instantly (pure client state until preview/execution syncs it).
 */
export function FeatureCard({
  feature,
  decision,
  expanded,
  onToggle,
  onChange,
  onReset,
}) {
  const { plan } = useApp();
  const kind = kindMeta(feature.kind);
  const status = statusMeta(decision?.status || 'recommended');
  const health = healthMeta(feature.health_score);
  const recommendation = feature.recommendation;

  const selectedAction = decision?.action || recommendation.action;
  const selectedParams = decision?.params || recommendation.params || {};

  const actionSpec = useMemo(
    () =>
      (feature.available_actions || []).find((entry) => entry.action === selectedAction) || null,
    [feature.available_actions, selectedAction],
  );

  const isTarget = feature.role === 'target';

  // Prefer the compiled plan (exact steps for the chosen parameters); before
  // the first sync, fall back to the catalogue's default-parameter rendering.
  const planColumn = plan?.columns?.find((column) => column.feature === feature.name);
  const stepLabels = planColumn?.step_labels ?? actionSpec?.step_labels ?? [];
  const stepsSource = planColumn?.steps ?? actionSpec?.steps ?? [];

  const handleAction = (action) => {
    const spec = (feature.available_actions || []).find((entry) => entry.action === action);
    const params = spec ? { ...spec.default_params } : {};
    onChange({
      action,
      params,
      status: resolveStatus(action, params, recommendation),
    });
  };

  const handleParam = (name, value) => {
    const params = { ...selectedParams, [name]: value };
    onChange({
      action: selectedAction,
      params,
      status: resolveStatus(selectedAction, params, recommendation),
    });
  };

  const highIssues = feature.anomalies.filter((item) => item.severity === 'high').length;

  return (
    <article
      className={cn(
        'panel overflow-hidden transition-all duration-200',
        expanded ? 'border-line-strong shadow-card-hover' : 'hover:border-line-strong',
        highIssues > 0 && expanded ? 'ring-1 ring-inset ring-danger/25' : '',
      )}
    >
      {/* ---------------- header ---------------- */}
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={expanded}
        className="flex w-full items-center gap-3 px-4 py-3.5 text-left transition-colors hover:bg-surface-2/60"
      >
        <span className="text-faint">
          {expanded ? (
            <ChevronDown className="h-4 w-4" aria-hidden="true" />
          ) : (
            <ChevronRight className="h-4 w-4" aria-hidden="true" />
          )}
        </span>

        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-2">
            <span className="truncate text-sm font-semibold text-fg">{feature.name}</span>
            <span
              className={cn(
                'rounded px-1.5 py-px text-[10px] font-semibold ring-1 ring-inset',
                kind.className,
              )}
            >
              {kind.label}
            </span>
            {isTarget ? <Badge variant="success">target</Badge> : null}
            {feature.anomalies.length > 0 ? (
              <Badge variant={highIssues > 0 ? 'danger' : 'warning'}>
                {feature.anomalies.length} issue{feature.anomalies.length > 1 ? 's' : ''}
              </Badge>
            ) : (
              <Badge variant="success">clean</Badge>
            )}
          </span>
          <span className="mt-1 block truncate text-[11px] text-muted">
            {isTarget
              ? 'Excluded from every transformation'
              : `${selectedAction === 'none' ? 'Bypassed' : actionSpec?.label || recommendation.label}`}
          </span>
        </span>

        {!isTarget ? (
          <span className="hidden w-32 shrink-0 sm:block" title={`Health score ${feature.health_score}/100 — ${health.label}`}>
            <span className="flex items-center justify-between text-[10px] text-faint">
              <span>health</span>
              <span className={cn('font-semibold', health.className)}>
                {feature.health_score}
              </span>
            </span>
            <span className="mt-1 block h-1.5 overflow-hidden rounded-full bg-surface-3">
              <span
                className={cn('block h-full rounded-full transition-all', health.bar)}
                style={{ width: `${feature.health_score}%` }}
              />
            </span>
          </span>
        ) : null}

        <Badge variant="outline" className={cn('shrink-0', status.className)}>
          {status.label}
        </Badge>
      </button>

      {/* ---------------- body ---------------- */}
      {expanded ? (
        <div className="border-t border-line px-4 py-4 animate-fade-in">
          <div className="grid gap-5 xl:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
            {/* diagnosis */}
            <div className="space-y-4">
              <StatsStrip feature={feature} />

              {feature.anomalies.length > 0 ? (
                <div className="space-y-2.5">
                  <p className="label-caps">Diagnosis</p>
                  {feature.anomalies.map((anomaly) => {
                    const meta = severityMeta(anomaly.severity);
                    return (
                      <div
                        key={`${anomaly.type}-${anomaly.metric}`}
                        className="rounded-lg border border-line bg-surface-2/70 p-3"
                      >
                        <div className="flex flex-wrap items-center gap-2">
                          <span
                            className={cn(
                              'rounded px-1.5 py-px text-[10px] font-semibold uppercase tracking-wide ring-1 ring-inset',
                              meta.className,
                            )}
                          >
                            {meta.label}
                          </span>
                          <span className="text-xs font-semibold capitalize text-fg">
                            {anomaly.type.replace(/_/g, ' ')}
                          </span>
                          <span className="text-[11px] tabular-nums text-muted">{anomaly.metric}</span>
                        </div>
                        <p className="mt-1.5 text-xs text-muted">{plainText(anomaly.detail)}</p>
                        <p className="mt-1.5 border-l-2 border-brand/50 pl-2.5 text-[11px] leading-relaxed text-faint">
                          {plainText(anomaly.justification)}
                        </p>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="flex items-center gap-2 rounded-lg bg-success/10 px-3 py-2.5 text-xs text-success">
                  <CircleCheck className="h-4 w-4" aria-hidden="true" />
                  No anomaly detected — every monitored statistic is within thresholds.
                </div>
              )}

              <div className="rounded-lg border border-brand/30 bg-brand/5 p-3">
                <div className="flex items-center gap-2 text-xs font-semibold text-brand-400">
                  <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                  Recommendation · {recommendation.label}
                </div>
                <p className="mt-1.5 text-[11px] leading-relaxed text-muted">
                  {plainText(recommendation.rationale)}
                </p>
              </div>
            </div>

            {/* controls */}
            <div className="space-y-4">
              {isTarget ? (
                <div className="rounded-lg border border-success/30 bg-success/10 p-3 text-xs leading-relaxed text-success">
                  <strong className="block font-semibold">Target column</strong>
                  <span className="text-muted">
                    {plainText(recommendation.rationale)}
                  </span>
                </div>
              ) : (
                <>
                  <div className="space-y-1.5">
                    <Label htmlFor={`action-${feature.name}`}>Cleaning action</Label>
                    <Select
                      id={`action-${feature.name}`}
                      value={selectedAction}
                      onChange={(event) => handleAction(event.target.value)}
                    >
                      {(feature.available_actions || []).map((entry) => (
                        <option key={entry.action} value={entry.action}>
                          {entry.label}
                        </option>
                      ))}
                    </Select>
                    <p className="text-[10px] leading-relaxed text-faint">
                      {actionSpec?.description}
                    </p>
                  </div>

                  {actionSpec && Object.keys(actionSpec.params || {}).length > 0 ? (
                    <div className="space-y-3 rounded-lg border border-line bg-surface-2/60 p-3">
                      <p className="label-caps">Parameters</p>
                      {Object.entries(actionSpec.params).map(([name, spec]) => (
                        <ParamControl
                          key={name}
                          name={name}
                          spec={spec}
                          value={selectedParams[name]}
                          onChange={handleParam}
                        />
                      ))}
                    </div>
                  ) : null}

                  {stepsSource.length ? (
                    <div>
                      <p className="label-caps mb-1.5">
                        Pipeline steps
                        {!planColumn ? (
                          <span className="ml-1.5 font-normal normal-case text-faint">
                            (defaults — refresh the preview to compile)
                          </span>
                        ) : null}
                      </p>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {stepLabels.map((label, index) => (
                          <span key={`${label}-${index}`} className="flex items-center gap-1.5">
                            {index > 0 ? <span className="text-[10px] text-faint">→</span> : null}
                            <span className="rounded-md bg-surface-2 px-2 py-1 text-[10px] font-medium text-muted ring-1 ring-inset ring-line">
                              {label}
                            </span>
                          </span>
                        ))}
                      </div>
                    </div>
                  ) : null}

                  <div className="flex flex-wrap gap-2">
                    <Button
                      size="sm"
                      variant={selectedAction === recommendation.action ? 'secondary' : 'primary'}
                      onClick={() =>
                        onChange({
                          action: recommendation.action,
                          params: { ...recommendation.params },
                          status: 'recommended',
                        })
                      }
                      disabled={
                        selectedAction === recommendation.action &&
                        decision?.status === 'recommended'
                      }
                    >
                      <Wand2 className="h-3.5 w-3.5" aria-hidden="true" />
                      Use recommendation
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => handleAction('none')}
                      disabled={selectedAction === 'none'}
                    >
                      Bypass
                    </Button>
                    <Button size="sm" variant="ghost" onClick={onReset} disabled={!decision}>
                      <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                      Reset
                    </Button>
                  </div>
                </>
              )}
            </div>
          </div>
        </div>
      ) : null}
    </article>
  );
}
