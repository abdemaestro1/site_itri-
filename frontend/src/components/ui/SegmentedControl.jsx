import { cn } from '../../lib/cn';

/**
 * Pill-style segmented control used for section navigation
 * (EDA sections, learning type, before/after preview…).
 */
export function SegmentedControl({ options, value, onChange, size = 'md', className, ariaLabel }) {
  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      className={cn(
        'inline-flex flex-wrap items-center gap-1 rounded-lg border border-line bg-surface-2 p-1',
        className,
      )}
    >
      {options.map((option) => {
        const active = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            role="tab"
            aria-selected={active}
            disabled={option.disabled}
            onClick={() => onChange(option.value)}
            className={cn(
              'inline-flex items-center gap-2 rounded-md font-medium transition-all duration-150',
              size === 'sm' ? 'h-7 px-2.5 text-[11px]' : 'h-8 px-3 text-xs',
              active
                ? 'bg-surface text-fg shadow-sm ring-1 ring-inset ring-line-strong'
                : 'text-muted hover:text-fg hover:bg-surface/60',
              option.disabled && 'cursor-not-allowed opacity-40 hover:bg-transparent',
            )}
          >
            {option.icon ? <option.icon className="h-3.5 w-3.5" aria-hidden="true" /> : null}
            {option.label}
            {option.badge !== undefined && option.badge !== null ? (
              <span
                className={cn(
                  'rounded px-1.5 py-px text-[10px] font-semibold tabular-nums',
                  active ? 'bg-brand/20 text-brand-400' : 'bg-surface-3 text-faint',
                )}
              >
                {option.badge}
              </span>
            ) : null}
          </button>
        );
      })}
    </div>
  );
}
