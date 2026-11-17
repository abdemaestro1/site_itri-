import { useMemo, useState } from 'react';
import { Search } from 'lucide-react';
import { Table, Tbody, Td, Th, Thead, Tr } from '../ui/Table';
import { Badge } from '../ui/Badge';
import { EmptyState } from '../ui/EmptyState';
import { Input } from '../ui/Field';
import { kindMeta, formatNumber, formatPercent, truncate } from '../../lib/format';

function MissingBar({ pct }) {
  const tone = pct === 0 ? 'bg-success' : pct < 5 ? 'bg-warning' : 'bg-danger';
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-surface-3">
        <div className={`h-full rounded-full ${tone}`} style={{ width: `${Math.min(100, pct)}%` }} />
      </div>
      <span className="tabular-nums text-xs text-muted">{formatPercent(pct, 2)}</span>
    </div>
  );
}

/** Feature summary grid: name, semantic type, missing counts, unique values. */
export function FeatureSummaryTable({ features }) {
  const [query, setQuery] = useState('');
  const [kindFilter, setKindFilter] = useState('all');

  const kinds = useMemo(() => {
    const set = new Set((features || []).map((feature) => feature.kind));
    return ['all', ...Array.from(set)];
  }, [features]);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return (features || []).filter((feature) => {
      if (kindFilter !== 'all' && feature.kind !== kindFilter) return false;
      if (!needle) return true;
      return (
        feature.name.toLowerCase().includes(needle) ||
        feature.kind.toLowerCase().includes(needle) ||
        feature.dtype.toLowerCase().includes(needle)
      );
    });
  }, [features, query, kindFilter]);

  if (!features?.length) {
    return <EmptyState title="No features" description="The profile has not been computed yet." />;
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative w-full sm:max-w-xs">
          <Search
            className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-faint"
            aria-hidden="true"
          />
          <Input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search a feature…"
            className="pl-9"
            aria-label="Search features"
          />
        </div>
        <div className="flex flex-wrap gap-1.5">
          {kinds.map((kind) => (
            <button
              key={kind}
              type="button"
              onClick={() => setKindFilter(kind)}
              className={`rounded-md px-2.5 py-1.5 text-[11px] font-medium capitalize transition-colors ${
                kindFilter === kind
                  ? 'bg-brand/15 text-brand-400 ring-1 ring-inset ring-brand/30'
                  : 'bg-surface-2 text-muted hover:text-fg'
              }`}
            >
              {kind === 'all' ? `All (${features.length})` : kind}
            </button>
          ))}
        </div>
      </div>

      <Table>
        <Thead>
          <Tr>
            <Th>Feature</Th>
            <Th>Semantic type</Th>
            <Th>Pandas dtype</Th>
            <Th>Missing</Th>
            <Th>Unique values</Th>
            <Th>Example</Th>
          </Tr>
        </Thead>
        <Tbody>
          {filtered.map((feature) => {
            const meta = kindMeta(feature.kind);
            return (
              <Tr key={feature.name}>
                <Td>
                  <div className="flex items-center gap-2">
                    <span className="font-medium text-fg">{feature.name}</span>
                    {feature.role === 'target' ? <Badge variant="success">target</Badge> : null}
                    {feature.constant ? <Badge variant="warning">constant</Badge> : null}
                  </div>
                </Td>
                <Td>
                  <span
                    className={`inline-flex rounded-md px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset ${meta.className}`}
                  >
                    {meta.label}
                  </span>
                </Td>
                <Td>
                  <code className="rounded bg-surface-2 px-1.5 py-0.5 text-[11px] text-muted">
                    {feature.dtype}
                  </code>
                </Td>
                <Td>
                  <div className="space-y-1">
                    <MissingBar pct={feature.missing_pct} />
                    <span className="text-[11px] text-faint">
                      {formatNumber(feature.missing)} cell(s)
                    </span>
                  </div>
                </Td>
                <Td>
                  <span className="tabular-nums text-fg">{formatNumber(feature.unique)}</span>
                  <span className="ml-1 text-[11px] text-faint">
                    ({formatPercent(feature.unique_pct, 1)})
                  </span>
                </Td>
                <Td>
                  <span className="block max-w-[220px] truncate text-xs text-muted" title={String(feature.example ?? '')}>
                    {feature.example === null || feature.example === undefined
                      ? '—'
                      : truncate(String(feature.example), 34)}
                  </span>
                </Td>
              </Tr>
            );
          })}
          {filtered.length === 0 ? (
            <Tr>
              <Td colSpan={6} className="py-8 text-center text-muted">
                No feature matches “{query}”.
              </Td>
            </Tr>
          ) : null}
        </Tbody>
      </Table>
    </div>
  );
}
