import { cn } from '../../lib/cn';

export function Table({ className, children, ...props }) {
  return (
    <div className="w-full overflow-auto rounded-lg border border-line">
      <table className={cn('w-full border-collapse text-sm', className)} {...props}>
        {children}
      </table>
    </div>
  );
}

export function Thead({ className, children, sticky = true }) {
  return (
    <thead
      className={cn(
        'bg-surface-2 text-left',
        sticky && 'sticky top-0 z-10 shadow-[0_1px_0_0_rgb(var(--border))]',
        className,
      )}
    >
      {children}
    </thead>
  );
}

export function Tbody({ className, children }) {
  return <tbody className={cn('divide-y divide-line', className)}>{children}</tbody>;
}

export function Tr({ className, children, ...props }) {
  return (
    <tr className={cn('transition-colors hover:bg-surface-2/60', className)} {...props}>
      {children}
    </tr>
  );
}

export function Th({ className, children, ...props }) {
  return (
    <th className={cn('table-head font-semibold text-faint', className)} {...props}>
      {children}
    </th>
  );
}

export function Td({ className, children, ...props }) {
  return (
    <td className={cn('table-cell', className)} {...props}>
      {children}
    </td>
  );
}
