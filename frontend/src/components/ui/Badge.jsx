import { cva } from 'class-variance-authority';
import { cn } from '../../lib/cn';

const badgeVariants = cva(
  'inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset whitespace-nowrap',
  {
    variants: {
      variant: {
        default: 'bg-surface-2 text-muted ring-line',
        brand: 'bg-brand/15 text-brand-400 ring-brand/30',
        success: 'bg-success/15 text-success ring-success/30',
        warning: 'bg-warning/15 text-warning ring-warning/30',
        danger: 'bg-danger/15 text-danger ring-danger/30',
        info: 'bg-sky-500/15 text-sky-400 ring-sky-500/30',
        violet: 'bg-violet-500/15 text-violet-400 ring-violet-500/30',
        outline: 'bg-transparent text-muted ring-line-strong',
      },
    },
    defaultVariants: { variant: 'default' },
  },
);

export function Badge({ className, variant, children, ...props }) {
  return (
    <span className={cn(badgeVariants({ variant }), className)} {...props}>
      {children}
    </span>
  );
}

export function Dot({ className }) {
  return (
    <span
      className={cn('inline-block h-1.5 w-1.5 rounded-full bg-current', className)}
      aria-hidden="true"
    />
  );
}

export { badgeVariants };
