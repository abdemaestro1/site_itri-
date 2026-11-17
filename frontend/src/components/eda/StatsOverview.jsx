import { Table, Tbody, Td, Th, Thead, Tr } from '../ui/Table';
import { Badge } from '../ui/Badge';
import { EmptyState } from '../ui/EmptyState';
import { formatDecimal, formatNumber, formatPercent } from '../../lib/format';

function SkewBadge({ skew }) {
  if (skew === null || skew === undefined) return <span className="text-faint">—</span>;
  const magnitude = Math.abs(skew);
  if (magnitude > 2) return <Badge variant="danger">skew {skew.toFixed(2)}</Badge>;
  if (magnitude > 1) return <Badge variant="warning">skew {skew.toFixed(2)}</Badge>;
  return <span className="tabular-nums text-muted">{skew.toFixed(2)}</span>;
}

function OutlierCell({ count, pct }) {
  if (!count) return <span className="text-faint">0</span>;
  const tone = pct >= 10 ? 'text-danger' : pct >= 2 ? 'text-warning' : 'text-muted';
  return (
    <span className={tone}>
      <span className="tabular-nums">{formatNumber(count)}</span>
      <span className="ml-1 text-[11px] opacity-70">({formatPercent(pct, 2)})</span>
    </span>
  );
}

/** Statistical metrics overview: mean/std/min/percentiles + categorical mode stats. */
export function StatsOverview({ statistics, categoricalStats }) {
  const hasNumeric = statistics?.length > 0;
  const hasCategorical = categoricalStats?.length > 0;

  if (!hasNumeric && !hasCategorical) {
    return (
      <EmptyState
        title="No statistics available"
        description="Numeric and categorical metrics appear once the profile is computed."
      />
    );
  }

  return (
    <div className="space-y-6">
      {hasNumeric ? (
        <section className="space-y-3">
          <div>
            <h3 className="text-sm font-semibold text-fg">Numeric features</h3>
            <p className="text-xs text-muted">
              Descriptive statistics computed on non-null values · percentiles at 25 / 50 / 75 ·
              outliers counted with Tukey fences (1.5 × IQR)
            </p>
          </div>
          <Table>
            <Thead>
              <Tr>
                <Th>Feature</Th>
                <Th>Count</Th>
                <Th>Mean</Th>
                <Th>Std</Th>
                <Th>Min</Th>
                <Th>25 %</Th>
                <Th>Median</Th>
                <Th>75 %</Th>
                <Th>Max</Th>
                <Th>IQR</Th>
                <Th>Skew</Th>
                <Th>Zeros</Th>
                <Th>Outliers</Th>
              </Tr>
            </Thead>
            <Tbody>
              {statistics.map((stat) => (
                <Tr key={stat.name}>
                  <Td className="font-medium text-fg">{stat.name}</Td>
                  <Td className="tabular-nums text-muted">{formatNumber(stat.count)}</Td>
                  <Td className="tabular-nums">{formatDecimal(stat.mean)}</Td>
                  <Td className="tabular-nums">{formatDecimal(stat.std)}</Td>
                  <Td className="tabular-nums">{formatDecimal(stat.min)}</Td>
                  <Td className="tabular-nums text-muted">{formatDecimal(stat.p25)}</Td>
                  <Td className="tabular-nums text-muted">{formatDecimal(stat.median)}</Td>
                  <Td className="tabular-nums text-muted">{formatDecimal(stat.p75)}</Td>
                  <Td className="tabular-nums">{formatDecimal(stat.max)}</Td>
                  <Td className="tabular-nums text-muted">{formatDecimal(stat.iqr)}</Td>
                  <Td>
                    <SkewBadge skew={stat.skew} />
                  </Td>
                  <Td className="tabular-nums text-muted">{formatNumber(stat.zeros)}</Td>
                  <Td>
                    <OutlierCell count={stat.outliers_iqr} pct={stat.outliers_pct} />
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        </section>
      ) : null}

      {hasCategorical ? (
        <section className="space-y-3">
          <div>
            <h3 className="text-sm font-semibold text-fg">Categorical &amp; boolean features</h3>
            <p className="text-xs text-muted">
              Cardinality, dominant category and rare-level share (categories under 1 % of rows)
            </p>
          </div>
          <Table>
            <Thead>
              <Tr>
                <Th>Feature</Th>
                <Th>Type</Th>
                <Th>Count</Th>
                <Th>Unique</Th>
                <Th>Top value</Th>
                <Th>Top share</Th>
                <Th>Rare levels</Th>
                <Th>Rare share</Th>
              </Tr>
            </Thead>
            <Tbody>
              {categoricalStats.map((stat) => (
                <Tr key={stat.name}>
                  <Td className="font-medium text-fg">{stat.name}</Td>
                  <Td>
                    <Badge variant="violet">{stat.kind}</Badge>
                  </Td>
                  <Td className="tabular-nums text-muted">{formatNumber(stat.count)}</Td>
                  <Td className="tabular-nums">{formatNumber(stat.unique)}</Td>
                  <Td>
                    <span className="block max-w-[200px] truncate text-muted" title={String(stat.top ?? '')}>
                      {stat.top ?? '—'}
                    </span>
                  </Td>
                  <Td className="tabular-nums">{formatPercent(stat.top_pct, 2)}</Td>
                  <Td className="tabular-nums">
                    {stat.rare_categories > 0 ? (
                      <span className="text-warning">{stat.rare_categories}</span>
                    ) : (
                      <span className="text-faint">0</span>
                    )}
                  </Td>
                  <Td className="tabular-nums text-muted">{formatPercent(stat.rare_pct, 2)}</Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        </section>
      ) : null}
    </div>
  );
}
