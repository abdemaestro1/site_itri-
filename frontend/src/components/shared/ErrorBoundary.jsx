import { Component } from 'react';
import { AlertTriangle, RotateCcw } from 'lucide-react';
import { Button } from '../ui/Button';

/** Catches render-time crashes so a single broken view never blanks the app. */
export class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    // Surface the failure in the console for debugging.
    console.error('[DataPrep Studio] render error:', error, info);
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;

    return (
      <div className="flex min-h-screen items-center justify-center bg-bg p-6">
        <div className="panel w-full max-w-lg p-6 animate-fade-up">
          <span className="flex h-11 w-11 items-center justify-center rounded-lg bg-danger/15 text-danger ring-1 ring-inset ring-danger/30">
            <AlertTriangle className="h-5 w-5" aria-hidden="true" />
          </span>
          <h1 className="mt-4 text-lg font-semibold text-fg">Something went wrong</h1>
          <p className="mt-2 text-sm leading-relaxed text-muted">
            The interface hit an unexpected error. Reloading usually fixes it — if it keeps
            happening, the details below help diagnose the cause.
          </p>
          <pre className="mt-4 max-h-48 overflow-auto rounded-lg border border-line bg-surface-2 p-3 text-[11px] text-muted">
            {String(error?.message || error)}
          </pre>
          <div className="mt-5 flex gap-2">
            <Button onClick={() => window.location.reload()}>
              <RotateCcw className="h-4 w-4" aria-hidden="true" />
              Reload application
            </Button>
            <Button variant="ghost" onClick={() => this.setState({ error: null })}>
              Dismiss
            </Button>
          </div>
        </div>
      </div>
    );
  }
}
