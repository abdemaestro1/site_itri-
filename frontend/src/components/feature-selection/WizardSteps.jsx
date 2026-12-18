import { Check } from 'lucide-react';
import { cn } from '../../lib/cn';

/**
 * Horizontal wizard step indicator for the feature-selection flow.
 *
 * Renders every step as a numbered pill: completed steps get a check mark,
 * the active step is highlighted with the brand ring, and future steps stay
 * muted. Clicking a *reachable* step jumps back to it (you can never jump
 * forward past a step whose prerequisites are missing — the parent decides
 * that by passing `maxReached`).
 */
export function WizardSteps({ steps, current, maxReached = current, onSelect }) {
  return (
    <nav aria-label="Feature selection steps" className="mb-5">
      <ol className="flex flex-wrap items-center gap-1.5">
        {steps.map((step, index) => {
          const done = index < current;
          const active = index === current;
          const reachable = index <= maxReached;

          return (
            <li key={step.key} className="flex items-center gap-1.5">
              {index > 0 ? (
                <span
                  className={cn(
                    'hidden h-px w-6 sm:block',
                    index <= current ? 'bg-brand/50' : 'bg-line',
                  )}
                  aria-hidden="true"
                />
              ) : null}
              <button
                type="button"
                disabled={!reachable}
                onClick={() => reachable && onSelect?.(index)}
                aria-current={active ? 'step' : undefined}
                className={cn(
                  'flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors',
                  active
                    ? 'bg-brand/15 text-fg ring-1 ring-inset ring-brand/40'
                    : done
                      ? 'text-muted hover:bg-surface-2 hover:text-fg'
                      : 'text-faint',
                  !reachable && 'cursor-not-allowed opacity-60',
                )}
              >
                <span
                  className={cn(
                    'flex h-5 w-5 items-center justify-center rounded-md text-[10px] font-bold tabular-nums',
                    active
                      ? 'bg-brand text-white'
                      : done
                        ? 'bg-success/20 text-success'
                        : 'bg-surface-2 text-faint',
                  )}
                >
                  {done ? <Check className="h-3 w-3" strokeWidth={3} aria-hidden="true" /> : index + 1}
                </span>
                <span className="hidden sm:inline">{step.label}</span>
              </button>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
