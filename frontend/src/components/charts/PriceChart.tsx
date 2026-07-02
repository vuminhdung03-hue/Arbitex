import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatChartTime, formatPct } from "../../api/client";
import type { PriceSnapshot } from "../../api/markets";

interface PriceChartProps {
  snapshots: PriceSnapshot[];
}

interface ChartPoint {
  time: string;
  yes: number;
  label: string;
}

export function PriceChart({ snapshots }: PriceChartProps) {
  const points: ChartPoint[] = [...snapshots]
    .reverse()
    .map((s) => ({
      time: s.captured_at,
      yes: parseFloat(s.yes_price),
      label: formatChartTime(s.captured_at),
    }));

  if (points.length === 0) {
    return (
      <p className="py-8 text-center text-sm text-text-muted">No price history yet</p>
    );
  }

  return (
    <ResponsiveContainer width="100%" height={160}>
      <LineChart data={points}>
        <CartesianGrid strokeDasharray="3 3" stroke="#252d3d" vertical={false} />
        <XAxis
          dataKey="label"
          tick={{ fill: "#535c6e", fontSize: 11 }}
          axisLine={false}
          tickLine={false}
        />
        <YAxis
          domain={[0, 1]}
          tickFormatter={(v: number) => `${(v * 100).toFixed(0)}%`}
          tick={{ fill: "#535c6e", fontSize: 11 }}
          axisLine={false}
          tickLine={false}
        />
        <Tooltip
          contentStyle={{
            background: "#1d2333",
            border: "1px solid #303a50",
            borderRadius: "6px",
          }}
          labelStyle={{ color: "#8892a4", fontSize: 11 }}
          itemStyle={{ color: "#e8eaf0", fontSize: 12 }}
          formatter={(value: number) => [formatPct(value), "YES"]}
          labelFormatter={(_, payload) => {
            const row = payload?.[0]?.payload as ChartPoint | undefined;
            return row?.label ?? "";
          }}
        />
        <Line
          type="monotone"
          dataKey="yes"
          stroke="#818cf8"
          strokeWidth={2}
          dot={false}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}
