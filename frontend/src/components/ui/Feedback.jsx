import { AlertTriangle, CheckCircle2, Info, XCircle } from 'lucide-react';
import { cn } from '../../lib/cn';

const TONES = {
  info: { icon: Info, className: 'border-sky-500/30 bg-sky-500/10 text-sky-400', title: 'text-sky-400' },
  success: {
    icon: CheckCircle2,
    className: 'border-success/30 bg-success/10 text-success',
    title: 'text-success',
  },
  warning: {
    icon: AlertTriangle,
    className: 'border-warning/30 bg-warning/10 text-warning',
    title: 'text-warning',
  },
  danger: {
    icon: XCircle,
    className: 'border-danger/30 bg-danger/10 text-danger',
    title: 'text-danger',
  },
};

/** Inline message block used for warnings, hints and validation feedback. */
export function Callout({ tone = 'info', title, children, className, icon: Icon }) {
  const config = TONES[tone] || TONES.info;
  const ResolvedIcon = Icon || config.icon;
  return (
    <div
      className={cn(
        'flex items-start gap-3 rounded-lg border px-3.5 py-3 text-xs leading-relaxed',
        config.className,
        className,
      )}
      role={tone === 'danger' ? 'alert' : 'note'}
    >
      <ResolvedIcon className="mt-px h-4 w-4 shrink-0" aria-hidden="true" />
      <div className="min-w-0">
        {title ? <p className={cn('font-semibold', config.title)}>{title}</p> : null}
        <div className={cn(title && 'mt-1', 'text-muted')}>{children}</div>
      </div>
    </div>
  );
}

export function ProgressBar({ value, max = 100, tone = 'brand', className, label }) {
  const percent = Math.max(0, Math.min(100, (Number(value) / max) * 100));
  const tones = {
    brand: 'bg-brand',
    success: 'bg-success',
    warning: 'bg-warning',
    danger: 'bg-danger',
  };
  return (
    <div className={cn('w-full', className)}>
      {label ? (
        <div className="mb-1.5 flex items-center justify-between text-[11px] text-muted">
          <span>{label}</span>
          <span className="tabular-nums text-fg">{Math.round(percent)} %</span>
        </div>
      ) : null}
      <div
        className="h-2 w-full overflow-hidden rounded-full bg-surface-3"
        role="progressbar"
        aria-valuenow={Math.round(percent)}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <div
          className={cn('h-full rounded-full transition-all duration-500', tones[tone])}
          style={{ width: `${percent}%` }}
        />
      </div>
    </div>
  );
}

/** Native-title tooltip wrapper (zero-dependency, accessible via `title`). */
export function Tooltip({ label, children, className }) {
  return (
    <span title={label} className={cn('inline-flex', className)}>
      {children}
    </span>
  );
}
