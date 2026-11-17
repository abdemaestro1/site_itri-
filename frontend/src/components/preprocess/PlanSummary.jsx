import { useMemo } from 'react';
import { ArrowRight, Eye, RotateCcw, ShieldCheck, TriangleAlert } from 'lucide-react';
import { useApp } from '../../store/AppContext';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Switch } from '../ui/Switch';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../ui/Card';
import { formatNumber, statusMeta } from '../../lib/format';

/**
 * Right-hand column of the Cleaning Hub: live plan counters, the two global
 * row-level options, engine warnings and the navigation buttons.
 */
export function PlanSummary({ onGoToExecution, featureCount }) {
  const { analysis, config, decisions, options, setOption, resetAllDecisions, loadPreview, plan, busy } =
    useApp();

  const counts = useMemo(() => {
    const tally = {
      recommended: 0,
      custom: 0,
      bypassed: 0,
      dropped: 0,
      auto: 0,
      untouched: 0,
    };
    (analysis?.features || []).forEach((feature) => {
      if (feature.role === 'target') return;
      const decision = decisions[feature.name];
      if (!decision) {
        tally.untouched += 1;
        tally.auto += 1;
        return;
      }
      const key = decision.status || 'auto';
      if (key in tally) tally[key] += 1;
      else tally.untouched += 1;
    });
    return tally;
  }, [analysis, decisions]);

  const rows = [
    { status: 'recommended', count: counts.recommended },
    { status: 'custom', count: counts.custom },
    { status: 'bypassed', count: counts.bypassed },
    { status: 'dropped', count: counts.dropped },
  ];

  const changed =
    counts.custom + counts.bypassed + counts.dropped + counts.untouched;
  const totalFeatures = featureCount ?? (analysis?.features || []).filter((f) => f.role !== 'target').length;

  return (
    <div className="space-y-4 xl:sticky xl:top-24 xl:self-start">
      <Card className="animate-fade-up">
        <CardHeader>
          <div>
            <CardTitle>Pipeline plan</CardTitle>
            <CardDescription>
              {changed === 0
                ? 'All features follow the engine recommendation'
                : `${changed} of ${totalFeatures} features overridden`}
            </CardDescription>
          </div>
          <Badge variant="brand">{analysis?.summary?.features_flagged ?? 0} flagged</Badge>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-2 gap-2">
            {rows.map((row) => {
              const meta = statusMeta(row.status);
              return (
                <div
                  key={row.status}
                  className="rounded-lg border border-line bg-surface-2/70 px-3 py-2.5"
                >
                  <div className="flex items-center gap-1.5">
                    <span className={`h-1.5 w-1.5 rounded-full ${meta.dot}`} aria-hidden="true" />
                    <span className="text-[10px] uppercase tracking-wide text-faint">
                      {meta.label}
                    </span>
                  </div>
                  <p className="mt-1 text-lg font-semibold tabular-nums text-fg">{row.count}</p>
                </div>
              );
            })}
          </div>

          {plan ? (
            <div className="rounded-lg border border-line bg-surface-2/60 px-3 py-2.5 text-[11px] text-muted">
              Estimated output:{' '}
              <strong className="text-fg">{formatNumber(plan.estimated_output_columns)}</strong>{' '}
              columns
              {plan.estimated_rows !== null && plan.estimated_rows !== undefined ? (
                <>
                  {' '}
                  · <strong className="text-fg">{formatNumber(plan.estimated_rows)}</strong> rows
                </>
              ) : null}
            </div>
          ) : null}

          {plan?.warnings?.length ? (
            <div className="space-y-1.5">
              {plan.warnings.map((warning) => (
                <div
                  key={warning}
                  className="flex items-start gap-2 rounded-lg border border-warning/30 bg-warning/10 px-3 py-2 text-[11px] leading-relaxed text-warning"
                >
                  <TriangleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span>{warning}</span>
                </div>
              ))}
            </div>
          ) : null}

          <Button variant="ghost" size="sm" onClick={resetAllDecisions} className="w-full">
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            Reset every override
          </Button>
        </CardContent>
      </Card>

      <Card className="animate-fade-up" style={{ animationDelay: '60ms' }}>
        <CardHeader>
          <div>
            <CardTitle>Row-level operations</CardTitle>
            <CardDescription>Applied to the whole table before splitting</CardDescription>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <Switch
            id="opt-dup"
            label="Drop duplicate rows"
            description="Removes exact copies — a duplicate in both train and test would inflate accuracy."
            checked={options.drop_duplicates}
            onChange={(value) => setOption('drop_duplicates', value)}
          />
          <Switch
            id="opt-missing-target"
            label="Drop unlabelled rows"
            description="Rows without a target value cannot be used for supervised training."
            checked={options.drop_missing_target}
            onChange={(value) => setOption('drop_missing_target', value)}
            disabled={config?.learning_type !== 'supervised'}
          />
          <div className="flex items-start gap-2 rounded-lg border border-line bg-surface-2/60 px-3 py-2.5 text-[11px] leading-relaxed text-muted">
            <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-success" aria-hidden="true" />
            <span>
              Every statistic below is fitted on the training split only, then applied to the held-out
              rows — no leakage.
            </span>
          </div>
        </CardContent>
      </Card>

      <div className="flex flex-col gap-2">
        <Button variant="secondary" onClick={() => loadPreview()} loading={busy.preview}>
          <Eye className="h-4 w-4" aria-hidden="true" />
          Refresh before/after preview
        </Button>
        <Button onClick={onGoToExecution} size="lg">
          Go to execution
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Button>
      </div>
    </div>
  );
}
