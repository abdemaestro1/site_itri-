import { ChevronDown } from 'lucide-react';
import { cn } from '../../lib/cn';

const fieldBase =
  'w-full rounded-lg border border-line bg-surface-2 px-3 text-sm text-fg placeholder:text-faint ' +
  'transition-colors focus:border-brand/60 focus:outline-none focus:ring-2 focus:ring-brand/25 ' +
  'disabled:cursor-not-allowed disabled:opacity-60';

export function Input({ className, invalid, ...props }) {
  return (
    <input
      className={cn(fieldBase, 'h-10', invalid && 'border-danger/60', className)}
      {...props}
    />
  );
}

export function Select({ className, children, invalid, ...props }) {
  return (
    <div className="relative">
      <select
        className={cn(
          fieldBase,
          'h-10 appearance-none pr-9 cursor-pointer',
          invalid && 'border-danger/60',
          className,
        )}
        {...props}
      >
        {children}
      </select>
      <ChevronDown
        className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-faint"
        aria-hidden="true"
      />
    </div>
  );
}

export function Label({ className, children, htmlFor, hint }) {
  return (
    <label
      htmlFor={htmlFor}
      className={cn('flex items-baseline justify-between gap-2 text-xs font-medium text-muted', className)}
    >
      <span>{children}</span>
      {hint ? <span className="text-[10px] font-normal text-faint">{hint}</span> : null}
    </label>
  );
}

export function Textarea({ className, ...props }) {
  return <textarea className={cn(fieldBase, 'py-2', className)} {...props} />;
}
