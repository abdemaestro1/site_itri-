import { Loader2 } from 'lucide-react';
import { cn } from '../../lib/cn';

export function Spinner({ className, size = 16, label }) {
  return (
    <span className="inline-flex items-center gap-2" role="status" aria-live="polite">
      <Loader2
        className={cn('animate-spin text-brand', className)}
        style={{ width: size, height: size }}
        aria-hidden="true"
      />
      {label ? <span className="text-xs text-muted">{label}</span> : null}
    </span>
  );
}

/** Full-panel loading state used while a page fetches its data. */
export function LoadingState({ label = 'Loading…', className }) {
  return (
    <div
      className={cn(
        'flex flex-col items-center justify-center gap-3 rounded-xl border border-line bg-surface py-16',
        className,
      )}
    >
      <Spinner size={26} />
      <p className="text-sm text-muted">{label}</p>
    </div>
  );
}

export function Skeleton({ className }) {
  return (
    <div
      className={cn('relative overflow-hidden rounded-md bg-surface-2', className)}
      aria-hidden="true"
    >
      <div className="absolute inset-0 -translate-x-full animate-shimmer bg-gradient-to-r from-transparent via-white/5 to-transparent" />
    </div>
  );
}
