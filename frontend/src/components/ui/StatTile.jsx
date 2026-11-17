import { cn } from '../../lib/cn';

/** KPI tile used across the dashboard headers. */
export function StatTile({
  label,
  value,
  sublabel,
  icon: Icon,
  tone = 'default',
  className,
  children,
}) {
  const tones = {
    default: 'text-fg',
    brand: 'text-brand-400',
    success: 'text-success',
    warning: 'text-warning',
    danger: 'text-danger',
    info: 'text-sky-400',
  };
  const iconTones = {
    default: 'bg-surface-2 text-muted ring-line',
    brand: 'bg-brand/15 text-brand-400 ring-brand/30',
    success: 'bg-success/15 text-success ring-success/30',
    warning: 'bg-warning/15 text-warning ring-warning/30',
    danger: 'bg-danger/15 text-danger ring-danger/30',
    info: 'bg-sky-500/15 text-sky-400 ring-sky-500/30',
  };

  return (
    <div
      className={cn(
        'panel panel-hover flex items-start gap-3 px-4 py-3.5 animate-fade-up',
        className,
      )}
    >
      {Icon ? (
        <span
          className={cn(
            'flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ring-1 ring-inset',
            iconTones[tone],
          )}
        >
          <Icon className="h-4.5 w-4.5" style={{ width: 18, height: 18 }} aria-hidden="true" />
        </span>
      ) : null}
      <div className="min-w-0 flex-1">
        <p className="label-caps truncate">{label}</p>
        <p className={cn('mt-1 truncate text-xl font-semibold tabular-nums', tones[tone])}>
          {value}
        </p>
        {sublabel ? <p className="mt-0.5 truncate text-[11px] text-faint">{sublabel}</p> : null}
        {children}
      </div>
    </div>
  );
}
