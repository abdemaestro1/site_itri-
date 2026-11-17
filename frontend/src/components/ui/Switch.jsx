import { Check } from 'lucide-react';
import { cn } from '../../lib/cn';

/** Accessible on/off switch used for pipeline options. */
export function Switch({ checked, onChange, disabled, label, description, id }) {
  return (
    <div className="flex items-start justify-between gap-4">
      <div className="min-w-0">
        <label
          htmlFor={id}
          className={cn(
            'block cursor-pointer text-sm font-medium text-fg',
            disabled && 'cursor-not-allowed opacity-60',
          )}
        >
          {label}
        </label>
        {description ? (
          <p className="mt-0.5 text-xs leading-relaxed text-muted">{description}</p>
        ) : null}
      </div>
      <button
        type="button"
        id={id}
        role="switch"
        aria-checked={checked}
        aria-label={label}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={cn(
          'relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border transition-colors duration-200',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand/60 focus-visible:ring-offset-2 focus-visible:ring-offset-bg',
          checked ? 'border-brand/60 bg-brand' : 'border-line-strong bg-surface-3',
          disabled && 'cursor-not-allowed opacity-50',
        )}
      >
        <span
          className={cn(
            'inline-flex h-4.5 w-4.5 transform items-center justify-center rounded-full bg-white shadow transition-transform duration-200',
            checked ? 'translate-x-6' : 'translate-x-1',
          )}
          style={{ height: 18, width: 18 }}
        >
          {checked ? <Check className="h-3 w-3 text-brand" strokeWidth={3} /> : null}
        </span>
      </button>
    </div>
  );
}
