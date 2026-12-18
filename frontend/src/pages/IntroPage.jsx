import { useEffect, useState } from 'react';
import {
  ArrowRight,
  BarChart3,
  Check,
  Database,
  FileSpreadsheet,
  Lock,
  Moon,
  ShieldCheck,
  Sparkles,
  Sun,
  Wand2,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../store/AppContext';
import { AppIcon } from '../components/ui/AppIcon';
import { Button } from '../components/ui/Button';
import { cn } from '../lib/cn';

const STEPS = [
  {
    icon: FileSpreadsheet,
    title: 'Import',
    text: 'Drop in a CSV or Excel file — encoding, separators and column types are detected for you.',
  },
  {
    icon: BarChart3,
    title: 'Analyse',
    text: 'Every anomaly is surfaced with the statistic that proves it, plus a recommended fix.',
  },
  {
    icon: Wand2,
    title: 'Clean & export',
    text: 'Run the leakage-safe pipeline, then download the clean dataset and an Excel report.',
  },
];

const FEATURES = [
  {
    icon: ShieldCheck,
    title: 'Leakage-safe by design',
    text: 'Imputers, scalers and encoders are fitted on the training split only.',
  },
  {
    icon: Sparkles,
    title: 'Evidence, not guesses',
    text: 'Each fix ships with its justification and an accept / reject override.',
  },
  {
    icon: Database,
    title: 'Nothing is stored',
    text: 'Files live in server memory for your session and are never written to disk.',
  },
  {
    icon: BarChart3,
    title: 'Full exploration',
    text: 'Percentiles, missing-value heatmap, correlations and distributions in one view.',
  },
  {
    icon: Check,
    title: 'Live before / after',
    text: 'Preview the transformed rows before you commit to running the pipeline.',
  },
  {
    icon: Lock,
    title: 'Honest evaluation',
    text: 'Metrics and the confusion matrix are computed on the held-out test split only.',
  },
];

const PREVIEW = [
  { field: 'age', raw: '42 ', clean: '42', action: 'trimmed' },
  { field: 'income', raw: 'n/a', clean: '38 420', action: 'imputed' },
  { field: 'city', raw: 'paris', clean: 'Paris', action: 'normalised' },
  { field: 'signup', raw: '13/04/24', clean: '2024-04-13', action: 'parsed' },
  { field: 'row 18', raw: 'duplicate', clean: 'removed', action: 'dropped' },
];

function scrollToSection(id) {
  document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

/** Landing page — shown before any data is inserted. */
export function IntroPage() {
  const { theme, toggleTheme } = useApp();
  const navigate = useNavigate();
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  return (
    <div className="relative min-h-screen overflow-x-clip">
      {/* ---------------------------------------------------------- ambience */}
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden">
        <div className="absolute -top-40 -left-32 h-[34rem] w-[34rem] rounded-full bg-brand/25 blur-[110px] animate-orb-a" />
        <div className="absolute top-1/3 -right-40 h-[30rem] w-[30rem] rounded-full bg-sky-500/20 blur-[110px] animate-orb-b" />
        <div className="absolute -bottom-32 left-1/4 h-80 w-80 rounded-full bg-cyan-400/10 blur-[100px] animate-pulse-soft" />
        <div
          className="absolute inset-0 grid-heatmap opacity-40"
          style={{
            maskImage: 'radial-gradient(ellipse at 50% 0%, black 0%, transparent 75%)',
            WebkitMaskImage: 'radial-gradient(ellipse at 50% 0%, black 0%, transparent 75%)',
          }}
        />
      </div>

      {/* ------------------------------------------------------------- header */}
      <header
        className={cn(
          'sticky top-0 z-30 transition-all duration-200',
          scrolled ? 'border-b border-line bg-bg/80 backdrop-blur-md' : 'border-b border-transparent',
        )}
      >
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-5">
          <div className="flex items-center gap-2.5">
            <AppIcon size={32} className="h-8 w-8 rounded-lg shadow-glow" />
            <span className="text-sm font-semibold tracking-tight text-fg">Data Cleaner</span>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={toggleTheme}
              aria-label="Toggle colour theme"
              className="flex h-9 w-9 items-center justify-center rounded-lg border border-line bg-surface text-muted transition-colors hover:border-line-strong hover:text-fg"
            >
              {theme === 'dark' ? (
                <Sun className="h-4 w-4" aria-hidden="true" />
              ) : (
                <Moon className="h-4 w-4" aria-hidden="true" />
              )}
            </button>
            <Button size="sm" onClick={() => navigate('/import')}>
              Get started
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          </div>
        </div>
      </header>

      {/* -------------------------------------------------------------- hero */}
      <section className="mx-auto max-w-6xl px-5 pb-16 pt-10 md:pt-16">
        <div className="grid items-center gap-12 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
          <div>
            <span className="inline-flex items-center gap-2 rounded-full border border-brand/30 bg-brand/10 px-3 py-1 text-[11px] font-semibold uppercase tracking-wider text-brand-400 animate-fade-up">
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              Data preparation, done right
            </span>

            <h1
              className="mt-5 text-4xl font-semibold leading-[1.08] tracking-tight text-fg sm:text-5xl md:text-6xl animate-fade-up"
              style={{ animationDelay: '60ms' }}
            >
              Messy data in.
              <br />
              <span className="text-gradient">Clean data out.</span>
            </h1>

            <p
              className="mt-5 max-w-xl text-base leading-relaxed text-muted animate-fade-up"
              style={{ animationDelay: '120ms' }}
            >
              Data Cleaner profiles your spreadsheet, explains every anomaly with the statistics
              behind it, and runs a leakage-safe pipeline you can trust — then hands you the clean
              dataset and a ready-made Excel report.
            </p>

            <div
              className="mt-8 flex flex-wrap items-center gap-3 animate-fade-up"
              style={{ animationDelay: '180ms' }}
            >
              <Button size="lg" onClick={() => navigate('/import')}>
                Upload a dataset
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Button>
              <Button variant="secondary" size="lg" onClick={() => scrollToSection('how')}>
                See how it works
              </Button>
            </div>

            <ul
              className="mt-8 flex flex-wrap gap-x-6 gap-y-2 text-xs text-faint animate-fade-up"
              style={{ animationDelay: '240ms' }}
            >
              {['CSV · TSV · XLS · XLSX', 'Nothing written to disk', 'No account required'].map(
                (item) => (
                  <li key={item} className="flex items-center gap-1.5">
                    <Check className="h-3.5 w-3.5 text-success" aria-hidden="true" />
                    {item}
                  </li>
                ),
              )}
            </ul>
          </div>

          {/* -------------------------------------------------- preview mock */}
          <div className="relative animate-fade-up" style={{ animationDelay: '200ms' }}>
            <div
              aria-hidden="true"
              className="absolute -inset-8 rounded-[2rem] bg-gradient-to-br from-brand/30 via-sky-500/10 to-transparent blur-2xl"
            />
            <div className="relative overflow-hidden rounded-2xl border border-line bg-surface shadow-card-hover animate-float-slow">
              <div className="flex items-center justify-between border-b border-line bg-surface-2/60 px-4 py-3">
                <div className="flex items-center gap-2">
                  <span className="flex h-6 w-6 items-center justify-center rounded-md bg-success/15 text-success ring-1 ring-inset ring-success/30">
                    <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                  </span>
                  <span className="text-xs font-semibold text-fg">Cleaning preview</span>
                </div>
                <span className="label-caps">employees.csv</span>
              </div>

              <div className="grid grid-cols-[64px_minmax(0,1fr)_14px_minmax(0,1fr)] items-center gap-2 px-4 pb-1 pt-3">
                <span className="label-caps">Field</span>
                <span className="label-caps text-danger/80">Raw</span>
                <span />
                <span className="label-caps text-success">Clean</span>
              </div>

              <ul className="px-3 pb-3">
                {PREVIEW.map((row, index) => (
                  <li
                    key={row.field}
                    className="grid grid-cols-[64px_minmax(0,1fr)_14px_minmax(0,1fr)] items-center gap-2 rounded-lg px-1 py-2 transition-colors hover:bg-surface-2/70 animate-fade-up"
                    style={{ animationDelay: `${260 + index * 70}ms` }}
                  >
                    <span className="truncate text-[11px] text-faint" title={row.field}>
                      {row.field}
                    </span>
                    <span
                      className="truncate font-mono text-xs text-danger/90 line-through decoration-danger/50"
                      title={row.raw}
                    >
                      {row.raw}
                    </span>
                    <ArrowRight className="h-3.5 w-3.5 shrink-0 text-faint" aria-hidden="true" />
                    <span className="flex min-w-0 items-center gap-1.5" title={row.action}>
                      <Check className="h-3.5 w-3.5 shrink-0 text-success" aria-hidden="true" />
                      <span className="truncate font-mono text-xs font-medium text-fg">
                        {row.clean}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>

              <div className="flex items-center justify-between border-t border-line bg-surface-2/60 px-4 py-3 text-[11px]">
                <span className="text-muted">5 issues found · 5 fixed</span>
                <span className="font-semibold text-success">Quality score 98%</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* -------------------------------------------------------- how it works */}
      <section id="how" className="border-t border-line bg-surface/40 py-16">
        <div className="mx-auto max-w-6xl px-5">
          <div className="max-w-2xl">
            <p className="label-caps text-brand-400">How it works</p>
            <h2 className="mt-2 text-2xl font-semibold tracking-tight text-fg">
              Three steps between a raw file and a reportable dataset
            </h2>
          </div>

          <ol className="mt-9 grid gap-4 md:grid-cols-3">
            {STEPS.map((step, index) => (
              <li
                key={step.title}
                className="group relative rounded-2xl border border-line bg-surface p-5 transition-all duration-200 hover:border-brand/40 hover:shadow-card-hover animate-fade-up"
                style={{ animationDelay: `${index * 90}ms` }}
              >
                <div className="flex items-center gap-3">
                  <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-sky-500 text-white shadow-glow">
                    <step.icon className="h-4.5 w-4.5" style={{ width: 18, height: 18 }} aria-hidden="true" />
                  </span>
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-faint">
                    Step {index + 1}
                  </span>
                </div>
                <h3 className="mt-4 text-sm font-semibold text-fg">{step.title}</h3>
                <p className="mt-1.5 text-xs leading-relaxed text-muted">{step.text}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      {/* ------------------------------------------------------------ features */}
      <section className="py-16">
        <div className="mx-auto max-w-6xl px-5">
          <div className="max-w-2xl">
            <p className="label-caps text-brand-400">Why Data Cleaner</p>
            <h2 className="mt-2 text-2xl font-semibold tracking-tight text-fg">
              Professional-grade cleaning, without the notebook
            </h2>
          </div>

          <div className="mt-9 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map((feature, index) => (
              <div
                key={feature.title}
                className="rounded-2xl border border-line bg-surface p-5 transition-all duration-200 hover:border-line-strong hover:shadow-card-hover animate-fade-up"
                style={{ animationDelay: `${index * 60}ms` }}
              >
                <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-brand/15 text-brand-400 ring-1 ring-inset ring-brand/30">
                  <feature.icon className="h-4 w-4" aria-hidden="true" />
                </span>
                <h3 className="mt-4 text-sm font-semibold text-fg">{feature.title}</h3>
                <p className="mt-1.5 text-xs leading-relaxed text-muted">{feature.text}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* --------------------------------------------------------------- cta */}
      <section className="mx-auto max-w-6xl px-5 pb-16">
        <div className="relative overflow-hidden rounded-2xl border border-line bg-gradient-to-br from-brand/20 via-surface to-sky-500/10 px-6 py-10 text-center">
          <AppIcon
            size={44}
            className="mx-auto h-11 w-11 rounded-xl shadow-glow animate-float-slow"
          />
          <h2 className="mt-5 text-xl font-semibold tracking-tight text-fg sm:text-2xl">
            Ready to clean your first dataset?
          </h2>
          <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-muted">
            Upload a file and get a full anomaly report in seconds. Nothing is stored between
            sessions.
          </p>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            <Button size="lg" onClick={() => navigate('/import')}>
              Get started
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Button>
            <Button variant="outline" size="lg" onClick={() => scrollToSection('how')}>
              How it works
            </Button>
          </div>
        </div>
      </section>

      {/* ------------------------------------------------------------ footer */}
      <footer className="border-t border-line py-7">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-3 px-5 text-xs text-faint sm:flex-row">
          <span className="flex items-center gap-2">
            <AppIcon size={18} className="h-[18px] w-[18px] rounded" />
            Data Cleaner
          </span>
          <span>FastAPI · pandas · scikit-learn · React</span>
        </div>
      </footer>
    </div>
  );
}

export default IntroPage;
