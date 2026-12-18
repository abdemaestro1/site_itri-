import { useEffect, useRef, useState } from 'react';
import { ArrowRight, BarChart3, GitCompareArrows, Layers, ListChecks, PieChart, Target } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../store/AppContext';
import { PageHeader } from '../components/layout/PageHeader';
import { OverviewCards, KindBreakdown } from '../components/eda/OverviewCards';
import { FeatureSummaryTable } from '../components/eda/FeatureSummaryTable';
import { StatsOverview } from '../components/eda/StatsOverview';
import { MissingHeatmap } from '../components/eda/MissingHeatmap';
import { CorrelationMatrix } from '../components/eda/CorrelationMatrix';
import { DistributionGrid } from '../components/eda/DistributionGrid';
import { LoadingState } from '../components/ui/Spinner';
import { SegmentedControl } from '../components/ui/SegmentedControl';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { formatNumber, formatPercent } from '../lib/format';

const SECTIONS = [
  { value: 'summary', label: 'Feature grid', icon: ListChecks },
  { value: 'stats', label: 'Statistics', icon: BarChart3 },
  { value: 'missing', label: 'Missing', icon: Layers },
  { value: 'correlation', label: 'Correlation', icon: GitCompareArrows },
  { value: 'distributions', label: 'Distributions', icon: PieChart },
];

function TargetCard({ targetBlock, config }) {
  if (!targetBlock) return null;

  return (
    <Card className="animate-fade-up">
      <CardHeader>
        <div className="flex items-center gap-2">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-success/15 text-success ring-1 ring-inset ring-success/30">
            <Target className="h-4 w-4" aria-hidden="true" />
          </span>
          <div>
            <CardTitle>Target · {targetBlock.name}</CardTitle>
            <CardDescription>
              {targetBlock.task === 'classification' ? 'Classification' : 'Regression'} task ·{' '}
              {formatNumber(targetBlock.unique)} distinct value(s)
            </CardDescription>
          </div>
        </div>
        <Badge variant={targetBlock.missing > 0 ? 'danger' : 'success'}>
          {targetBlock.missing > 0
            ? `${targetBlock.missing} unlabelled rows`
            : 'fully labelled'}
        </Badge>
      </CardHeader>
      <CardContent>
        {targetBlock.task === 'classification' ? (
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
              <span>
                <strong className="text-fg">{formatNumber(targetBlock.n_classes)}</strong> classes
              </span>
              {targetBlock.imbalance_ratio !== null && targetBlock.imbalance_ratio !== undefined ? (
                <span>
                  minority share{' '}
                  <strong
                    className={targetBlock.imbalance_ratio < 0.1 ? 'text-warning' : 'text-success'}
                  >
                    {formatPercent(targetBlock.imbalance_ratio * 100, 1)}
                  </strong>
                </span>
              ) : null}
              {targetBlock.imbalance_ratio !== null && targetBlock.imbalance_ratio < 0.1 ? (
                <Badge variant="warning">imbalanced — consider stratified metrics</Badge>
              ) : null}
            </div>
            <div className="space-y-1.5">
              {(targetBlock.classes || []).slice(0, 8).map((entry) => (
                <div key={entry.label} className="flex items-center gap-2 text-xs">
                  <span className="w-32 truncate text-muted" title={entry.label}>
                    {entry.label}
                  </span>
                  <div className="h-2 flex-1 overflow-hidden rounded-full bg-surface-3">
                    <div
                      className="h-full rounded-full bg-brand"
                      style={{ width: `${Math.max(1.5, entry.pct)}%` }}
                    />
                  </div>
                  <span className="w-24 shrink-0 text-right tabular-nums text-faint">
                    {formatNumber(entry.count)} · {formatPercent(entry.pct, 1)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <p className="text-xs leading-relaxed text-muted">
            Continuous target with {formatNumber(targetBlock.unique)} distinct values — the split
            will be random (not stratified) and metrics should be evaluated with MAE / RMSE.
            {targetBlock.missing > 0 ? (
              <>
                {' '}
                <strong className="text-warning">
                  {targetBlock.missing} rows without a target will be excluded before splitting.
                </strong>
              </>
            ) : null}
          </p>
        )}
        {config?.learning_type === 'unsupervised' ? (
          <p className="mt-2 text-[11px] text-faint">Configured as unsupervised — no target used.</p>
        ) : null}
      </CardContent>
    </Card>
  );
}

export function EdaPage() {
  const { dataset, config, profile, loadProfile, busy } = useApp();
  const navigate = useNavigate();
  const [section, setSection] = useState('summary');
  const loadingRef = useRef(false);

  useEffect(() => {
    if (profile || loadingRef.current) return;
    loadingRef.current = true;
    loadProfile().finally(() => {
      loadingRef.current = false;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dataset?.dataset_id, config?.target]);

  if (!profile) {
    return (
      <div className="mx-auto max-w-6xl">
        <PageHeader
          eyebrow="Step 2 of 5"
          title="Exploratory data analysis"
          description="Understanding the data before touching it."
        />
        <LoadingState label={busy.profile ? 'Computing profile…' : 'Loading profile…'} />
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader
        eyebrow="Step 2 of 5"
        title="Exploratory data analysis"
        description="Everything below is measured on the raw file exactly as it was imported — this is the honest “before” state."
        actions={
          <Button onClick={() => navigate('/preprocessing')}>
            Continue to cleaning
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </Button>
        }
      />

      <div className="space-y-5">
        <OverviewCards overview={profile.overview} />
        <KindBreakdown overview={profile.overview} />

        {profile.target_block ? <TargetCard targetBlock={profile.target_block} config={config} /> : null}

        <div className="flex flex-col gap-3 rounded-xl border border-line bg-surface px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <SegmentedControl
            ariaLabel="EDA sections"
            value={section}
            onChange={setSection}
            options={SECTIONS}
          />
          <p className="text-[11px] text-faint">
            {profile.features.length} features · {profile.statistics.length} numeric ·{' '}
            {profile.distributions.length} charts
          </p>
        </div>

        <div key={section} className="animate-fade-up">
          {section === 'summary' ? <FeatureSummaryTable features={profile.features} /> : null}
          {section === 'stats' ? (
            <StatsOverview
              statistics={profile.statistics}
              categoricalStats={profile.categorical_stats}
            />
          ) : null}
          {section === 'missing' ? <MissingHeatmap missing={profile.missing} /> : null}
          {section === 'correlation' ? <CorrelationMatrix correlations={profile.correlations} /> : null}
          {section === 'distributions' ? (
            <DistributionGrid distributions={profile.distributions} />
          ) : null}
        </div>
      </div>
    </div>
  );
}
