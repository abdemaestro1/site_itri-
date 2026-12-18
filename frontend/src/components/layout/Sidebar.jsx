import {
  BarChart3,
  Database,
  Download,
  FileSpreadsheet,
  Filter,
  Lock,
  Moon,
  Plus,
  SlidersHorizontal,
  Sun,
  UploadCloud,
} from 'lucide-react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import { useApp } from '../../store/AppContext';
import { cn } from '../../lib/cn';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';

export const NAV_ITEMS = [
  {
    to: '/',
    label: 'Import & Configure',
    short: 'Import',
    step: 1,
    icon: UploadCloud,
    description: 'Upload a CSV / Excel file and choose the learning type',
  },
  {
    to: '/eda',
    label: 'Exploratory Analysis',
    short: 'EDA',
    step: 2,
    icon: BarChart3,
    description: 'Feature summary, statistics and visualisations',
  },
  {
    to: '/preprocessing',
    label: 'Cleaning Hub',
    short: 'Cleaning',
    step: 3,
    icon: SlidersHorizontal,
    description: 'Anomalies, recommendations and interactive overrides',
  },
  {
    to: '/feature-selection',
    label: 'Feature Selection',
    short: 'Select',
    step: 4,
    icon: Filter,
    description: 'Filter · wrapper · embedded methods to keep the best features',
  },
  {
    to: '/export',
    label: 'Execution & Export',
    short: 'Export',
    step: 5,
    icon: Download,
    description: 'Leakage-safe run, clean dataset and Excel report',
  },
];

function Brand() {
  return (
    <div className="flex items-center gap-3 px-5 py-5">
      <span className="relative flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-sky-500 shadow-glow">
        <FileSpreadsheet className="h-5 w-5 text-white" aria-hidden="true" />
      </span>
      <div className="min-w-0">
        <p className="truncate text-sm font-semibold tracking-tight text-fg">DataPrep Studio</p>
        <p className="truncate text-[11px] text-faint">Preprocessing &amp; Cleaning</p>
      </div>
    </div>
  );
}

export function Sidebar() {
  const { dataset, config, theme, toggleTheme, closeSession } = useApp();
  const location = useLocation();
  const navigate = useNavigate();

  const configured = Boolean(dataset && config);

  const handleNewDataset = async () => {
    await closeSession(true);
    navigate('/');
  };

  return (
    <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col border-r border-line bg-surface md:flex">
      <Brand />

      <nav className="flex-1 space-y-1 px-3" aria-label="Workflow steps">
        {NAV_ITEMS.map((item) => {
          const locked = item.step > 1 && !configured;
          const active =
            item.to === '/'
              ? location.pathname === '/'
              : location.pathname.startsWith(item.to);
          const Icon = item.icon;

          return (
            <NavLink
              key={item.to}
              to={locked ? '/' : item.to}
              aria-disabled={locked}
              className={cn(
                'group relative flex items-start gap-3 rounded-lg px-3 py-2.5 transition-all duration-150',
                active
                  ? 'bg-brand/15 text-fg ring-1 ring-inset ring-brand/30'
                  : locked
                    ? 'cursor-not-allowed text-faint opacity-60'
                    : 'text-muted hover:bg-surface-2 hover:text-fg',
              )}
              onClick={(event) => {
                if (locked) event.preventDefault();
              }}
              title={locked ? 'Import and configure a dataset first' : item.description}
            >
              <span
                className={cn(
                  'mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md ring-1 ring-inset transition-colors',
                  active
                    ? 'bg-brand/20 text-brand-400 ring-brand/40'
                    : 'bg-surface-2 text-faint ring-line group-hover:text-muted',
                )}
              >
                {locked ? (
                  <Lock className="h-3.5 w-3.5" aria-hidden="true" />
                ) : (
                  <Icon className="h-4 w-4" aria-hidden="true" />
                )}
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-2">
                  <span className="truncate text-[13px] font-medium">{item.label}</span>
                  <span
                    className={cn(
                      'rounded px-1 py-px text-[10px] font-semibold tabular-nums',
                      active ? 'bg-brand/25 text-brand-300' : 'bg-surface-2 text-faint',
                    )}
                  >
                    {item.step}
                  </span>
                </span>
                <span className="mt-0.5 block truncate text-[11px] text-faint">
                  {item.description}
                </span>
              </span>
            </NavLink>
          );
        })}
      </nav>

      {dataset ? (
        <div className="mx-3 mb-3 rounded-lg border border-line bg-surface-2 p-3">
          <div className="flex items-center gap-2">
            <Database className="h-3.5 w-3.5 shrink-0 text-brand-400" aria-hidden="true" />
            <p className="truncate text-xs font-medium text-fg" title={dataset.filename}>
              {dataset.filename}
            </p>
          </div>
          <p className="mt-1.5 text-[11px] tabular-nums text-faint">
            {dataset.rows} rows · {dataset.columns} columns
          </p>
          {config ? (
            <div className="mt-2 flex flex-wrap gap-1.5">
              <Badge variant={config.learning_type === 'supervised' ? 'brand' : 'info'}>
                {config.learning_type === 'supervised' ? 'Supervised' : 'Unsupervised'}
              </Badge>
              {config.target ? (
                <Badge variant="success">target: {config.target}</Badge>
              ) : null}
            </div>
          ) : (
            <div className="mt-2">
              <Badge variant="warning">configuration pending</Badge>
            </div>
          )}
        </div>
      ) : null}

      <div className="space-y-2 border-t border-line px-3 py-3">
        <Button
          variant="secondary"
          size="sm"
          className="w-full justify-start"
          onClick={handleNewDataset}
        >
          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
          New dataset
        </Button>
        <button
          type="button"
          onClick={toggleTheme}
          className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs text-muted transition-colors hover:bg-surface-2 hover:text-fg"
        >
          {theme === 'dark' ? (
            <Sun className="h-3.5 w-3.5" aria-hidden="true" />
          ) : (
            <Moon className="h-3.5 w-3.5" aria-hidden="true" />
          )}
          {theme === 'dark' ? 'Light appearance' : 'Dark appearance'}
        </button>
      </div>
    </aside>
  );
}
