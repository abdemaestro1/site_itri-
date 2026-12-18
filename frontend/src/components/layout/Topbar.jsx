import { CheckCircle2, FileSpreadsheet, Loader2, Moon, Sun } from 'lucide-react';
import { useLocation } from 'react-router-dom';
import { useApp } from '../../store/AppContext';
import { cn } from '../../lib/cn';
import { Badge } from '../ui/Badge';
import { NAV_ITEMS } from './Sidebar';

function pageMeta(pathname) {
  if (pathname === '/') return NAV_ITEMS[0];
  return NAV_ITEMS.find((item) => item.to !== '/' && pathname.startsWith(item.to)) || NAV_ITEMS[0];
}

export function Topbar() {
  const { dataset, config, execution, busy, theme, toggleTheme, isConfigured } = useApp();
  const location = useLocation();
  const meta = pageMeta(location.pathname);

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-bg/85 backdrop-blur-md">
      <div className="flex h-16 items-center justify-between gap-4 px-4 md:px-6">
        <div className="flex min-w-0 items-center gap-3">
          <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-brand-500 to-sky-500 md:hidden">
            <FileSpreadsheet className="h-4.5 w-4.5 text-white" style={{ width: 18, height: 18 }} />
          </span>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="hidden text-[11px] font-semibold uppercase tracking-wider text-brand-400 md:inline">
                Step {meta.step} / 5
              </span>
              <span className="hidden text-faint md:inline">·</span>
              <h1 className="truncate text-[15px] font-semibold text-fg">{meta.label}</h1>
            </div>
            <p className="hidden truncate text-xs text-muted md:block">{meta.description}</p>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          {busy.profile || busy.analysis || busy.execute || busy.fsRun ? (
            <span className="hidden items-center gap-2 rounded-md border border-line bg-surface px-2.5 py-1.5 text-[11px] text-muted sm:inline-flex">
              <Loader2 className="h-3 w-3 animate-spin text-brand" aria-hidden="true" />
              Working…
            </span>
          ) : null}

          {dataset ? (
            <span
              className="hidden max-w-[220px] items-center gap-2 rounded-md border border-line bg-surface px-2.5 py-1.5 text-[11px] text-muted lg:inline-flex"
              title={`${dataset.filename} — ${dataset.rows} rows × ${dataset.columns} columns`}
            >
              <FileSpreadsheet className="h-3.5 w-3.5 shrink-0 text-faint" aria-hidden="true" />
              <span className="truncate">{dataset.filename}</span>
              <span className="shrink-0 tabular-nums text-faint">
                {dataset.rows}×{dataset.columns}
              </span>
            </span>
          ) : null}

          {isConfigured ? (
            <Badge variant={config.learning_type === 'supervised' ? 'brand' : 'info'}>
              {config.learning_type === 'supervised'
                ? `Supervised${config.target ? ` → ${config.target}` : ''}`
                : 'Unsupervised'}
            </Badge>
          ) : null}

          {execution ? (
            <span
              className="inline-flex items-center gap-1.5 rounded-md bg-success/15 px-2.5 py-1.5 text-[11px] font-semibold text-success ring-1 ring-inset ring-success/30"
              title="Pipeline executed — the clean dataset is ready to download"
            >
              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">Executed</span>
            </span>
          ) : null}

          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle colour theme"
            className="flex h-9 w-9 items-center justify-center rounded-lg border border-line bg-surface text-muted transition-colors hover:text-fg md:hidden"
          >
            {theme === 'dark' ? (
              <Sun className="h-4 w-4" aria-hidden="true" />
            ) : (
              <Moon className="h-4 w-4" aria-hidden="true" />
            )}
          </button>
        </div>
      </div>

      {/* Compact step indicator on small screens */}
      <div className="flex items-center gap-1.5 overflow-x-auto border-t border-line px-4 py-2 md:hidden">
        {NAV_ITEMS.map((item) => {
          const active =
            item.to === '/' ? location.pathname === '/' : location.pathname.startsWith(item.to);
          const locked = item.step > 1 && !isConfigured;
          return (
            <span
              key={item.to}
              className={cn(
                'flex shrink-0 items-center gap-1.5 rounded-md px-2 py-1 text-[11px] font-medium',
                active ? 'bg-brand/15 text-brand-400' : locked ? 'text-faint' : 'text-muted',
              )}
            >
              <span className="tabular-nums">{item.step}</span>
              {item.short}
            </span>
          );
        })}
      </div>
    </header>
  );
}
