import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowRight, Search, Sparkles, TriangleAlert } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../store/AppContext';
import { PageHeader } from '../components/layout/PageHeader';
import { FeatureCard } from '../components/preprocess/FeatureCard';
import { PlanSummary } from '../components/preprocess/PlanSummary';
import { PreviewTables } from '../components/preprocess/PreviewTables';
import { BalancingCard } from '../components/preprocess/BalancingCard';
import { LoadingState } from '../components/ui/Spinner';
import { SegmentedControl } from '../components/ui/SegmentedControl';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Input } from '../components/ui/Field';
import { EmptyState } from '../components/ui/EmptyState';
import { plainText, severityMeta, statusMeta } from '../lib/format';
import { cn } from '../lib/cn';

const FILTERS = [
  { value: 'all', label: 'All features' },
  { value: 'flagged', label: 'With issues' },
  { value: 'clean', label: 'Clean only' },
];

function DatasetFindings({ findings }) {
  if (!findings?.length) return null;
  return (
    <Card className="animate-fade-up">
      <CardHeader>
        <div>
          <CardTitle className="flex items-center gap-2">
            <TriangleAlert className="h-4 w-4 text-warning" aria-hidden="true" />
            Dataset-level findings
          </CardTitle>
          <CardDescription>
            Issues that concern the table as a whole rather than a single column
          </CardDescription>
        </div>
        <Badge variant="warning">{findings.length}</Badge>
      </CardHeader>
      <CardContent className="space-y-2.5">
        {findings.map((finding) => {
          const meta = severityMeta(finding.severity);
          return (
            <div
              key={`${finding.type}-${finding.detail}`}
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
                  {String(finding.type).replace(/_/g, ' ')}
                </span>
                {finding.metric ? (
                  <span className="text-[11px] tabular-nums text-muted">{finding.metric}</span>
                ) : null}
              </div>
              <p className="mt-1.5 text-xs text-muted">{plainText(finding.detail)}</p>
              {finding.justification ? (
                <p className="mt-1.5 border-l-2 border-brand/50 pl-2.5 text-[11px] leading-relaxed text-faint">
                  {plainText(finding.justification)}
                </p>
              ) : null}
            </div>
          );
        })}
      </CardContent>
    </Card>
  );
}

export function PreprocessingPage() {
  const { analysis, loadAnalysis, decisions, setDecision, resetDecision, preview, loadPreview, busy } =
    useApp();
  const navigate = useNavigate();

  const [filter, setFilter] = useState('all');
  const [query, setQuery] = useState('');
  const [expanded, setExpanded] = useState(() => new Set());
  const loadingRef = useRef(false);

  useEffect(() => {
    if (analysis || loadingRef.current) return;
    loadingRef.current = true;
    loadAnalysis().finally(() => {
      loadingRef.current = false;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const visibleFeatures = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return (analysis?.features || []).filter((feature) => {
      if (filter === 'flagged' && feature.anomalies.length === 0) return false;
      if (filter === 'clean' && feature.anomalies.length > 0) return false;
      if (needle && !feature.name.toLowerCase().includes(needle)) return false;
      return true;
    });
  }, [analysis, filter, query]);

  const toggle = (name) => {
    setExpanded((current) => {
      const next = new Set(current);
      if (next.has(name)) next.delete(name);
      else next.add(name);
      return next;
    });
  };

  const expandAll = () => setExpanded(new Set(visibleFeatures.map((feature) => feature.name)));
  const collapseAll = () => setExpanded(new Set());

  if (!analysis) {
    return (
      <div className="mx-auto max-w-7xl">
        <PageHeader
          eyebrow="Step 3 of 5"
          title="Preprocessing hub"
          description="Per-feature anomalies, statistical justification and interactive overrides."
        />
        <LoadingState label={busy.analysis ? 'Analysing every feature…' : 'Loading analysis…'} />
      </div>
    );
  }

  const flaggedCount = analysis.summary.features_flagged;

  return (
    <div className="mx-auto max-w-[1600px]">
      <PageHeader
        eyebrow="Step 3 of 5"
        title="Preprocessing hub"
        description={`Every feature is diagnosed with a statistical justification, given a recommended action, and left fully overridable — accept, customise or bypass.`}
        actions={
          <Button variant="secondary" onClick={() => navigate('/eda')}>
            Back to EDA
          </Button>
        }
      />

      {/* summary strip */}
      <div className="mb-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[
          { label: 'Features flagged', value: `${flaggedCount} / ${analysis.summary.features_total}`, tone: 'text-warning' },
          { label: 'High severity', value: analysis.summary.high, tone: 'text-danger' },
          { label: 'Medium severity', value: analysis.summary.medium, tone: 'text-warning' },
          { label: 'Dataset findings', value: analysis.summary.dataset_findings, tone: 'text-brand-400' },
        ].map((item) => (
          <div key={item.label} className="panel px-4 py-3">
            <p className="label-caps">{item.label}</p>
            <p className={cn('mt-1 text-xl font-semibold tabular-nums', item.tone)}>{item.value}</p>
          </div>
        ))}
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_400px]">
        {/* ---------------------- main column ---------------------- */}
        <div className="min-w-0 space-y-4">
          <DatasetFindings findings={analysis.dataset_findings} />

          {/* SMOTE control — renders only for eligible classification targets */}
          <BalancingCard />

          <div className="flex flex-col gap-3 rounded-xl border border-line bg-surface px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex flex-wrap items-center gap-3">
              <SegmentedControl
                ariaLabel="Feature filters"
                size="sm"
                value={filter}
                onChange={setFilter}
                options={[
                  ...FILTERS.map((option) => ({
                    ...option,
                    badge:
                      option.value === 'flagged'
                        ? flaggedCount
                        : option.value === 'clean'
                          ? analysis.summary.features_clean
                          : analysis.summary.features_total,
                  })),
                ]}
              />
              <div className="relative w-full sm:w-56">
                <Search
                  className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-faint"
                  aria-hidden="true"
                />
                <Input
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="Search feature…"
                  className="h-8 pl-9"
                  aria-label="Search features"
                />
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Button variant="ghost" size="sm" onClick={expandAll}>
                Expand all
              </Button>
              <Button variant="ghost" size="sm" onClick={collapseAll} disabled={!expanded.size}>
                Collapse all
              </Button>
            </div>
          </div>

          {visibleFeatures.length === 0 ? (
            <EmptyState
              icon={Sparkles}
              title="No feature matches this filter"
              description="Try a different filter or clear the search box."
            />
          ) : (
            <div className="space-y-3">
              {visibleFeatures.map((feature, index) => {
                const decision =
                  decisions[feature.name] ||
                  feature.decision || {
                    action: feature.recommendation.action,
                    params: feature.recommendation.params,
                    status: 'recommended',
                  };
                return (
                  <div
                    key={feature.name}
                    className="animate-fade-up"
                    style={{ animationDelay: `${Math.min(index * 40, 320)}ms` }}
                  >
                    <FeatureCard
                      feature={feature}
                      decision={decision}
                      expanded={expanded.has(feature.name)}
                      onToggle={() => toggle(feature.name)}
                      onChange={(next) => setDecision(feature.name, next)}
                      onReset={() => resetDecision(feature.name)}
                    />
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* ---------------------- side column ---------------------- */}
        <div className="min-w-0 space-y-4">
          <PlanSummary
            featureCount={analysis.summary.features_total}
            onGoToExecution={() => navigate('/export')}
          />
          <PreviewTables
            preview={preview}
            loading={Boolean(busy.preview)}
            onRefresh={loadPreview}
          />
        </div>
      </div>

      {/* footer hint */}
      <div className="mt-6 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface px-4 py-3">
        <p className="text-xs text-muted">
          Changes are held locally until you refresh the preview or execute — nothing is written to
          the dataset until then.
        </p>
        <Button onClick={() => navigate('/export')}>
          Continue to execution
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Button>
      </div>
    </div>
  );
}
