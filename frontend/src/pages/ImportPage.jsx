import { useEffect, useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  BarChart3,
  Database,
  FileSpreadsheet,
  Layers,
  Sparkles,
  Target,
  Trash2,
  Wand2,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../store/AppContext';
import { PageHeader } from '../components/layout/PageHeader';
import { FileDropzone } from '../components/shared/FileDropzone';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Callout } from '../components/ui/Feedback';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/Card';
import { SegmentedControl } from '../components/ui/SegmentedControl';
import { Select, Label } from '../components/ui/Field';
import { StatTile } from '../components/ui/StatTile';
import { kindMeta, formatBytes, formatNumber, formatPercent, plainText } from '../lib/format';

const HOW_IT_WORKS = [
  {
    icon: Database,
    title: 'Import',
    text: 'Drag a CSV or Excel file — encoding, separators and column types are detected automatically.',
  },
  {
    icon: BarChart3,
    title: 'Analyse',
    text: 'Feature grid, percentiles, missing heatmap, correlations and distributions in one place.',
  },
  {
    icon: Wand2,
    title: 'Clean & export',
    text: 'Statistically justified fixes, live before/after preview, leakage-safe run and an Excel report.',
  },
];

export function ImportPage() {
  const { dataset, config, upload, configure, busy, closeSession, pushToast } = useApp();
  const navigate = useNavigate();

  const [learningType, setLearningType] = useState('supervised');
  const [target, setTarget] = useState('');

  // Seed the form from an existing configuration (page reload / back button).
  useEffect(() => {
    if (config) {
      setLearningType(config.learning_type);
      setTarget(config.target || '');
    }
  }, [config]);

  const handleFile = async (file) => {
    const result = await upload(file);
    if (result) {
      setLearningType('supervised');
      setTarget('');
    }
  };

  const handleConfigure = async () => {
    if (learningType === 'supervised' && !target) {
      pushToast({
        type: 'warning',
        title: 'Target variable required',
        description: 'Pick the column the model should predict, or switch to Unsupervised.',
      });
      return;
    }
    const result = await configure(learningType, learningType === 'supervised' ? target : null);
    if (result) navigate('/eda');
  };

  const handleDiscard = async () => {
    await closeSession(true);
    setTarget('');
    setLearningType('supervised');
  };

  const canContinue = learningType === 'unsupervised' || Boolean(target);
  const kinds = dataset?.column_kinds || {};
  const kindEntries = Object.entries(kinds);

  /* ------------------------------------------------------------------ */
  /* State 1 — no dataset yet                                            */
  /* ------------------------------------------------------------------ */
  if (!dataset) {
    return (
      <div className="mx-auto max-w-5xl">
        <PageHeader
          eyebrow="Step 1 of 4"
          title="Import & configuration"
          description="Start by uploading the dataset you want to profile and clean. Files stay in server memory for this session only and are never written to disk."
          actions={
            <Button variant="ghost" size="sm" onClick={() => navigate('/')}>
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Home
            </Button>
          }
        />

        <div className="grid gap-6 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
          <Card className="animate-fade-up">
            <CardHeader>
              <div>
                <CardTitle>Upload dataset</CardTitle>
                <CardDescription>
                  CSV · TSV · XLS · XLSX — up to {100} MB, automatic encoding & separator detection
                </CardDescription>
              </div>
            </CardHeader>
            <CardContent>
              <FileDropzone
                onFile={handleFile}
                busy={Boolean(busy.upload)}
                progress={busy.uploadPercent || 0}
              />
            </CardContent>
          </Card>

          <div className="space-y-3">
            {HOW_IT_WORKS.map((item, index) => (
              <Card
                key={item.title}
                className="panel-hover animate-fade-up"
                style={{ animationDelay: `${index * 75}ms` }}
              >
                <CardContent className="flex items-start gap-3 py-4">
                  <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-brand/15 text-brand-400 ring-1 ring-inset ring-brand/30">
                    <item.icon className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <div>
                    <p className="text-sm font-semibold text-fg">
                      {index + 1}. {item.title}
                    </p>
                    <p className="mt-1 text-xs leading-relaxed text-muted">{item.text}</p>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        </div>
      </div>
    );
  }

  /* ------------------------------------------------------------------ */
  /* State 2 — dataset loaded, waiting for configuration                 */
  /* ------------------------------------------------------------------ */
  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        eyebrow="Step 1 of 4"
        title={config ? 'Dataset ready' : 'Configure the learning task'}
        description={
          config
            ? 'Your dataset is loaded and configured. Continue to the exploratory analysis or start over with a new file.'
            : 'Tell the platform how the data will be used. This decides whether a target column is required and how the train/test split is built.'
        }
        actions={
          <>
            <Button variant="ghost" size="sm" onClick={handleDiscard} loading={busy.close}>
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
              Discard dataset
            </Button>
            {config ? (
              <Button onClick={() => navigate('/eda')}>
                Go to EDA
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Button>
            ) : null}
          </>
        }
      />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        {/* --- summary ------------------------------------------------- */}
        <div className="space-y-4">
          <Card className="animate-fade-up">
            <CardHeader>
              <div className="flex items-center gap-3">
                <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-success/15 text-success ring-1 ring-inset ring-success/30">
                  <FileSpreadsheet className="h-5 w-5" aria-hidden="true" />
                </span>
                <div className="min-w-0">
                  <CardTitle className="truncate">{dataset.filename}</CardTitle>
                  <CardDescription>
                    {formatBytes(dataset.size_bytes)} · imported with automatic type inference
                  </CardDescription>
                </div>
              </div>
            </CardHeader>
            <CardContent>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                <StatTile label="Rows" value={formatNumber(dataset.rows)} icon={Database} />
                <StatTile label="Columns" value={formatNumber(dataset.columns)} icon={Layers} />
                <StatTile
                  label="Missing"
                  value={formatPercent(dataset.missing_pct)}
                  sublabel={`${formatNumber(dataset.total_missing)} cells`}
                  icon={Target}
                  tone={dataset.missing_pct > 10 ? 'warning' : 'success'}
                />
                <StatTile
                  label="Duplicates"
                  value={formatNumber(dataset.duplicate_rows)}
                  sublabel="exact copies"
                  icon={CopyIcon}
                  tone={dataset.duplicate_rows > 0 ? 'warning' : 'success'}
                />
                <StatTile label="Memory" value={`${dataset.memory_mb} MB`} icon={Database} />
                <StatTile
                  label="Columns typed"
                  value={`${kindEntries.length}`}
                  sublabel="auto-detected"
                  icon={Sparkles}
                  tone="brand"
                />
              </div>
            </CardContent>
          </Card>

          {dataset.warnings?.length ? (
            <Callout tone="warning" title="Import notes" className="animate-fade-up">
              <ul className="list-inside list-disc space-y-1">
                {dataset.warnings.map((warning) => (
                  <li key={warning}>{plainText(warning)}</li>
                ))}
              </ul>
            </Callout>
          ) : null}

          <Card className="animate-fade-up" style={{ animationDelay: '80ms' }}>
            <CardHeader>
              <div>
                <CardTitle>Detected columns</CardTitle>
                <CardDescription>
                  Semantic types drive which statistics and cleaning actions are available
                </CardDescription>
              </div>
            </CardHeader>
            <CardContent>
              <div className="flex flex-wrap gap-2">
                {kindEntries.map(([name, kind]) => {
                  const meta = kindMeta(kind);
                  const isTarget = config?.target === name;
                  return (
                    <span
                      key={name}
                      className="inline-flex items-center gap-2 rounded-lg border border-line bg-surface-2 px-2.5 py-1.5 text-xs"
                    >
                      <span className="max-w-[160px] truncate font-medium text-fg">{name}</span>
                      <span
                        className={`rounded px-1.5 py-px text-[10px] font-semibold ring-1 ring-inset ${meta.className}`}
                      >
                        {meta.label}
                      </span>
                      {isTarget ? <Badge variant="success">target</Badge> : null}
                    </span>
                  );
                })}
              </div>
            </CardContent>
          </Card>
        </div>

        {/* --- configuration ------------------------------------------- */}
        <Card className="h-fit animate-fade-up lg:sticky lg:top-24" style={{ animationDelay: '120ms' }}>
          <CardHeader>
            <div>
              <CardTitle>Learning configuration</CardTitle>
              <CardDescription>Required before analysis, cleaning and export</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="space-y-5">
            <div className="space-y-2">
              <Label>Learning type</Label>
              <SegmentedControl
                ariaLabel="Learning type"
                value={learningType}
                onChange={setLearningType}
                options={[
                  { value: 'supervised', label: 'Supervised', icon: Target },
                  { value: 'unsupervised', label: 'Unsupervised', icon: Layers },
                ]}
                className="w-full"
              />
              <p className="text-[11px] leading-relaxed text-faint">
                {learningType === 'supervised'
                  ? 'A labelled target is required. Transformations are fitted on the training split only, so labels never leak into features.'
                  : 'No target column. The pipeline is still fitted on a training split to keep every statistic honest.'}
              </p>
            </div>

            {learningType === 'supervised' ? (
              <div className="space-y-2 animate-fade-in">
                <Label htmlFor="target-select" hint="required">
                  Target variable
                </Label>
                <Select
                  id="target-select"
                  value={target}
                  onChange={(event) => setTarget(event.target.value)}
                  invalid={Boolean(target) === false}
                >
                  <option value="">Select the column to predict…</option>
                  {dataset.column_names.map((name) => (
                    <option key={name} value={name}>
                      {name} · {kindMeta(kinds[name]).label}
                    </option>
                  ))}
                </Select>
                {target ? (
                  <div className="flex items-center gap-2 text-[11px] text-muted">
                    <Badge variant="success">{kindMeta(kinds[target]).label}</Badge>
                    <span>
                      Task:{' '}
                      <strong className="text-fg">
                        {kinds[target] === 'numeric' ? 'regression (many distinct values)' : 'classification'}
                      </strong>
                    </span>
                  </div>
                ) : (
                  <p className="text-[11px] text-warning">Choose a target to continue.</p>
                )}
              </div>
            ) : (
              <Callout tone="info" title="Unsupervised mode">
                Every column is treated as a feature. The EDA tab will skip target-specific
                diagnostics such as class balance.
              </Callout>
            )}

            <Button
              className="w-full"
              size="lg"
              disabled={!canContinue}
              loading={busy.configure}
              onClick={handleConfigure}
            >
              {config ? 'Update configuration' : 'Start exploratory analysis'}
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Button>

            {config ? (
              <p className="text-center text-[11px] text-faint">
                Currently: {config.learning_type}
                {config.target ? ` → ${config.target}` : ''} ·{' '}
                {config.task || 'no task yet'}
              </p>
            ) : null}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function CopyIcon(props) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="h-4 w-4"
      {...props}
    >
      <rect x="9" y="9" width="13" height="13" rx="2" />
      <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
    </svg>
  );
}
