import { Table2 as CorrelationIcon } from 'lucide-react';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../ui/Card';
import { EmptyState } from '../ui/EmptyState';
import { correlationColor, truncate } from '../../lib/format';

/**
 * Pearson correlation matrix with a diverging indigo ↔ pink scale and an
 * explicit highlight on near-duplicate pairs (|r| ≥ 0.95).
 */
export function CorrelationMatrix({ correlations }) {
  const columns = correlations?.columns || [];
  const matrix = correlations?.matrix || [];

  if (columns.length < 2) {
    return (
      <EmptyState
        icon={CorrelationIcon}
        title="Not enough numeric features"
        description={
          correlations?.note ||
          'Correlation requires at least two numeric columns with non-zero variance.'
        }
      />
    );
  }

  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>Pearson correlation matrix</CardTitle>
          <CardDescription>
            Linear association between numeric features · values near ±1 mean near-duplicate
            information (multicollinearity is flagged at |r| ≥ 0.95)
          </CardDescription>
        </div>
        <div className="hidden items-center gap-2 text-[11px] text-faint sm:flex">
          <span>−1</span>
          <span
            className="h-2.5 w-28 rounded-full"
            style={{
              background:
                'linear-gradient(to right, rgb(244 114 182), rgb(244 114 182 / 0.12), rgb(99 102 241 / 0.12), rgb(99 102 241))',
            }}
            aria-hidden="true"
          />
          <span>+1</span>
        </div>
      </CardHeader>
      <CardContent>
        <div className="max-h-[520px] overflow-auto rounded-lg border border-line">
          <table className="w-full border-collapse text-xs">
            <thead className="sticky top-0 z-10 bg-surface-2">
              <tr>
                <th className="sticky left-0 z-20 min-w-[150px] bg-surface-2 px-3 py-2.5 text-left font-semibold text-faint">
                  Feature
                </th>
                {columns.map((column) => (
                  <th
                    key={column}
                    className="max-w-[110px] truncate px-2 py-2.5 text-center font-medium text-muted"
                    title={column}
                  >
                    {truncate(column, 14)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {matrix.map((row, rowIndex) => (
                <tr key={columns[rowIndex]} className="border-t border-line">
                  <th
                    className="sticky left-0 z-10 min-w-[150px] border-r border-line bg-surface px-3 py-2 text-left font-medium text-fg"
                    title={columns[rowIndex]}
                  >
                    <span className="block truncate">{truncate(columns[rowIndex], 22)}</span>
                  </th>
                  {row.map((value, cellIndex) => {
                    const isDiagonal = rowIndex === cellIndex;
                    const strong = value !== null && Math.abs(value) >= 0.95 && !isDiagonal;
                    return (
                      <td
                        key={`${columns[rowIndex]}-${columns[cellIndex]}`}
                        className={`px-2 py-2 text-center tabular-nums transition-colors ${
                          strong ? 'ring-1 ring-inset ring-warning/70' : ''
                        }`}
                        style={{
                          background: correlationColor(value),
                          color:
                            value === null
                              ? 'rgb(var(--faint))'
                              : Math.abs(value) >= 0.6 || isDiagonal
                                ? '#ffffff'
                                : 'rgb(var(--fg))',
                          fontWeight: isDiagonal ? 700 : 500,
                        }}
                        title={
                          value === null
                            ? 'undefined (constant column)'
                            : `r(${columns[rowIndex]}, ${columns[cellIndex]}) = ${value.toFixed(4)}`
                        }
                      >
                        {value === null ? '—' : value.toFixed(2)}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </CardContent>
    </Card>
  );
}
