import { useRef, useState } from 'react';
import { FileSpreadsheet, Loader2, UploadCloud } from 'lucide-react';
import { cn } from '../../lib/cn';
import { formatBytes } from '../../lib/format';
import { Button } from '../ui/Button';
import { ProgressBar } from '../ui/Feedback';

const ACCEPTED = ['.csv', '.tsv', '.txt', '.xls', '.xlsx', '.xlsm'];

function isAccepted(name) {
  const lower = String(name || '').toLowerCase();
  return ACCEPTED.some((extension) => lower.endsWith(extension));
}

/** Drag-and-drop uploader with click-to-browse and live progress. */
export function FileDropzone({ onFile, busy = false, progress = 0, disabled = false }) {
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState(null);
  const inputRef = useRef(null);

  const handleFiles = (fileList) => {
    const file = fileList?.[0];
    if (!file) return;
    if (!isAccepted(file.name)) {
      setError(`“${file.name}” is not supported — use CSV, TSV, XLS, XLSX or XLSM.`);
      return;
    }
    setError(null);
    onFile(file);
  };

  return (
    <div>
      <div
        role="button"
        tabIndex={disabled ? -1 : 0}
        aria-label="Upload a dataset file"
        onClick={() => !disabled && !busy && inputRef.current?.click()}
        onKeyDown={(event) => {
          if ((event.key === 'Enter' || event.key === ' ') && !disabled && !busy) {
            event.preventDefault();
            inputRef.current?.click();
          }
        }}
        onDragOver={(event) => {
          event.preventDefault();
          if (!disabled && !busy) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          if (!disabled && !busy) handleFiles(event.dataTransfer.files);
        }}
        className={cn(
          'relative flex cursor-pointer flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed px-6 py-12 text-center transition-all duration-200',
          dragging
            ? 'border-brand bg-brand/10 shadow-glow scale-[1.01]'
            : 'border-line-strong bg-surface-2/60 hover:border-brand/60 hover:bg-surface-2',
          (disabled || busy) && 'pointer-events-none opacity-70',
        )}
      >
        <input
          ref={inputRef}
          type="file"
          className="hidden"
          accept={ACCEPTED.join(',')}
          onChange={(event) => {
            handleFiles(event.target.files);
            event.target.value = '';
          }}
        />

        <span
          className={cn(
            'flex h-14 w-14 items-center justify-center rounded-2xl ring-1 ring-inset transition-transform',
            dragging ? 'bg-brand/25 text-brand-300 ring-brand/40' : 'bg-surface text-brand-400 ring-brand/30',
          )}
        >
          {busy ? (
            <Loader2 className="h-6 w-6 animate-spin" aria-hidden="true" />
          ) : (
            <UploadCloud className="h-6 w-6" aria-hidden="true" />
          )}
        </span>

        <div>
          <p className="text-sm font-semibold text-fg">
            {busy ? 'Reading and validating your file…' : dragging ? 'Release to import' : 'Drop your dataset here'}
          </p>
          <p className="mt-1 text-xs text-muted">
            {busy
              ? 'Detecting encoding, separators and column types.'
              : 'or click to browse — CSV, TSV, XLS, XLSX up to 100 MB'}
          </p>
        </div>

        {!busy ? (
          <span className="inline-flex flex-wrap items-center justify-center gap-1.5">
            {ACCEPTED.map((extension) => (
              <span
                key={extension}
                className="rounded border border-line bg-surface px-1.5 py-0.5 text-[10px] font-medium uppercase text-faint"
              >
                {extension}
              </span>
            ))}
          </span>
        ) : null}

        {busy ? (
          <div className="w-full max-w-xs pt-1">
            <ProgressBar value={progress} tone="brand" />
          </div>
        ) : null}
      </div>

      {error ? (
        <p className="mt-2 flex items-center gap-1.5 text-xs text-danger" role="alert">
          <FileSpreadsheet className="h-3.5 w-3.5" aria-hidden="true" />
          {error}
        </p>
      ) : null}
    </div>
  );
}

/** Small "drop another file" affordance used on the import page. */
export function ChangeFileButton({ onClick, filename }) {
  return (
    <Button variant="ghost" size="sm" onClick={onClick}>
      {filename ? `Replace ${filename}` : 'Choose another file'}
    </Button>
  );
}

export function formatFileSize(bytes) {
  return formatBytes(bytes);
}
