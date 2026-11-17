import { AlertTriangle, CheckCircle2, Info, X, XCircle } from 'lucide-react';
import { useApp } from '../../store/AppContext';
import { cn } from '../../lib/cn';

const STYLES = {
  success: {
    icon: CheckCircle2,
    className: 'border-success/40 bg-success/10',
    iconClass: 'text-success',
  },
  error: { icon: XCircle, className: 'border-danger/40 bg-danger/10', iconClass: 'text-danger' },
  warning: {
    icon: AlertTriangle,
    className: 'border-warning/40 bg-warning/10',
    iconClass: 'text-warning',
  },
  info: { icon: Info, className: 'border-sky-500/40 bg-sky-500/10', iconClass: 'text-sky-400' },
};

/** Bottom-right toast stack driven by AppContext. */
export function ToastStack() {
  const { toasts, dismissToast } = useApp();

  if (!toasts.length) return null;

  return (
    <div
      className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[min(380px,calc(100vw-2rem))] flex-col gap-2"
      role="region"
      aria-label="Notifications"
    >
      {toasts.map((toast) => {
        const config = STYLES[toast.type] || STYLES.info;
        const Icon = config.icon;
        return (
          <div
            key={toast.id}
            className={cn(
              'pointer-events-auto flex items-start gap-3 rounded-xl border px-4 py-3 shadow-lg backdrop-blur animate-slide-in-right',
              'bg-surface/95',
              config.className,
            )}
          >
            <Icon className={cn('mt-0.5 h-4.5 w-4.5 shrink-0', config.iconClass)} style={{ width: 18, height: 18 }} />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium text-fg">{toast.title}</p>
              {toast.description ? (
                <p className="mt-0.5 break-words text-xs leading-relaxed text-muted">
                  {toast.description}
                </p>
              ) : null}
            </div>
            <button
              type="button"
              onClick={() => dismissToast(toast.id)}
              aria-label="Dismiss notification"
              className="shrink-0 rounded p-0.5 text-faint transition-colors hover:text-fg"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
