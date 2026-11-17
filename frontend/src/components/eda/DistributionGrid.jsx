import { useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ChevronDown, ChevronUp, PieChart } from 'lucide-react';
import { Card, CardContent, CardHeader, CardTitle } from '../ui/Card';
import { Badge } from '../ui/Badge';
import { EmptyState } from '../ui/EmptyState';
import { Button } from '../ui/Button';
import { formatCompact, formatNumber, formatPercent, truncate } from '../../lib/format';

const CHART_COLORS = [
  'var(--chart-1)',
  'var(--chart-2)',
  'var(--chart-3)',
  'var(--chart-4)',
  'var(--chart-5)',
];

const axisTickProps = {
  fill: 'rgb(var(--muted))',
  fontSize: 10,
};

function ChartTooltip({ active, payload, label, formatter }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-line bg-surface px-3 py-2 shadow-lg">
      <p className="text-[11px] font-semibold text-fg">{label}</p>
      <p className="mt-0.5 text-[11px] text-muted">{formatter(payload[0])}</p>
    </div>
  );
}

function HistogramCard({ chart }) {
  const data = useMemo(
    () =>
      (chart.bins || []).map((bin) => ({
        label: `${formatCompact(bin.x0)}–${formatCompact(bin.x1)}`,
        count: bin.count,
        range: `[${bin.x0}, ${bin.x1})`,
      })),
    [chart.bins],
  );

  const skew = chart.skew;
  const skewBadge =
    skew === null || skew === undefined
      ? null
      : Math.abs(skew) > 2
        ? { variant: 'danger', text: `strong skew ${skew.toFixed(2)}` }
        : Math.abs(skew) > 1
          ? { variant: 'warning', text: `skew ${skew.toFixed(2)}` }
          : { variant: 'success', text: `balanced ${skew.toFixed(2)}` };

  return (
    <Card className="panel-hover">
      <CardHeader>
        <div className="min-w-0">
          <CardTitle className="truncate" title={chart.name}>
            {chart.name}
          </CardTitle>
          <p className="mt-0.5 text-[11px] text-faint">distribution · {data.length} bins</p>
        </div>
        {skewBadge ? <Badge variant={skewBadge.variant}>{skewBadge.text}</Badge> : null}
      </CardHeader>
      <CardContent>
        <div className="h-52 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 4, right: 8, bottom: 4, left: -18 }}>
              <CartesianGrid stroke="rgb(var(--grid-line) / 0.22)" strokeDasharray="3 3" vertical={false} />
              <XAxis dataKey="label" tick={axisTickProps} tickLine={false} axisLine={false} interval="preserveStartEnd" minTickGap={18} />
              <YAxis tick={axisTickProps} tickLine={false} axisLine={false} width={46} allowDecimals={false} />
              <Tooltip
                cursor={{ fill: 'rgb(var(--surface-3) / 0.55)' }}
                content={<ChartTooltip formatter={(p) => `${formatNumber(p.payload.count)} rows ${p.payload.range}`} />}
              />
              <Bar dataKey="count" fill="var(--chart-1)" radius={[3, 3, 0, 0]} maxBarSize={46} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </CardContent>
    </Card>
  );
}

function BarChartCard({ chart }) {
  const data = useMemo(
    () => (chart.bars || []).map((bar) => ({ label: String(bar.label), count: bar.count, pct: bar.pct })),
    [chart.bars],
  );

  if (!data.length) {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="truncate">{chart.name}</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-xs text-muted">No non-null values to chart.</p>
        </CardContent>
      </Card>
    );
  }

  return (
    <Card className="panel-hover">
      <CardHeader>
        <div className="min-w-0">
          <CardTitle className="truncate" title={chart.name}>
            {chart.name}
          </CardTitle>
          <p className="mt-0.5 text-[11px] text-faint">
            {data.length} value{data.length > 1 ? 's' : ''} · top frequencies
          </p>
        </div>
        <Badge variant="info">{chart.kind}</Badge>
      </CardHeader>
      <CardContent>
        <div className="h-52 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 4, right: 8, bottom: 4, left: -18 }}>
              <CartesianGrid stroke="rgb(var(--grid-line) / 0.22)" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="label"
                tick={{ ...axisTickProps, fontSize: 9 }}
                tickLine={false}
                axisLine={false}
                interval={0}
                angle={data.length > 6 ? -35 : 0}
                textAnchor={data.length > 6 ? 'end' : 'middle'}
                height={data.length > 6 ? 58 : 24}
                tickFormatter={(value) => truncate(value, 12)}
              />
              <YAxis tick={axisTickProps} tickLine={false} axisLine={false} width={46} allowDecimals={false} />
              <Tooltip
                cursor={{ fill: 'rgb(var(--surface-3) / 0.55)' }}
                content={<ChartTooltip formatter={(p) => `${formatNumber(p.payload.count)} rows · ${formatPercent(p.payload.pct, 2)}`} />}
              />
              <Bar dataKey="count" radius={[3, 3, 0, 0]} maxBarSize={42}>
                {data.map((entry, index) => (
                  <Cell key={entry.label} fill={CHART_COLORS[index % CHART_COLORS.length]} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </CardContent>
    </Card>
  );
}

/** Distribution charts: histograms for numeric, top-value bars for categories. */
export function DistributionGrid({ distributions }) {
  const [expanded, setExpanded] = useState(false);
  const charts = distributions || [];

  if (!charts.length) {
    return (
      <EmptyState
        icon={PieChart}
        title="No distributions"
        description="Numeric, categorical, boolean and datetime columns each get a chart once the profile is computed."
      />
    );
  }

  const visible = expanded ? charts : charts.slice(0, 6);

  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2 xl:grid-cols-3">
        {visible.map((chart) =>
          chart.chart === 'histogram' ? (
            <HistogramCard key={chart.name} chart={chart} />
          ) : (
            <BarChartCard key={chart.name} chart={chart} />
          ),
        )}
      </div>

      {charts.length > 6 ? (
        <div className="flex justify-center">
          <Button variant="secondary" size="sm" onClick={() => setExpanded((value) => !value)}>
            {expanded ? (
              <>
                <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                Show fewer charts
              </>
            ) : (
              <>
                <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                Show all {charts.length} charts
              </>
            )}
          </Button>
        </div>
      ) : null}
    </div>
  );
}
