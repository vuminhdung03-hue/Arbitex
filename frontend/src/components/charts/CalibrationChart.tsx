import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { metricBarColor, toSentenceCase } from "../../api/client";
import type { CalibrationEntry } from "../../api/insights";

interface CalibrationChartProps {
  scores: CalibrationEntry[];
}

const MIN_SAMPLE = 5;

export function CalibrationChart({ scores }: CalibrationChartProps) {
  const eligible = scores.filter((s) => s.sample_size >= MIN_SAMPLE);

  if (eligible.length === 0) {
    return (
      <p className="py-8 text-center text-sm text-text-muted">
        Need 5+ resolved signals per cause type
      </p>
    );
  }

  const data = eligible.map((s) => ({
    cause: toSentenceCase(s.cause),
    accuracy: s.accuracy,
    sample_size: s.sample_size,
  }));

  const height = Math.max(120, data.length * 36);

  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} layout="vertical" margin={{ left: 8, right: 24 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#252d3d" horizontal={false} />
        <XAxis
          type="number"
          domain={[0, 1]}
          tickFormatter={(v: number) => `${(v * 100).toFixed(0)}%`}
          tick={{ fill: "#535c6e", fontSize: 11 }}
          axisLine={false}
          tickLine={false}
        />
        <YAxis
          type="category"
          dataKey="cause"
          width={120}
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
          formatter={(value: number, _name, item) => {
            const row = item.payload as { sample_size: number };
            return [`${(value * 100).toFixed(1)}% (n=${row.sample_size})`, "Accuracy"];
          }}
        />
        <Bar dataKey="accuracy" barSize={20} radius={[0, 3, 3, 0]}>
          {data.map((entry) => (
            <Cell key={entry.cause} fill={metricBarColor(entry.accuracy)} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}
