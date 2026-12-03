import { useId } from "react";
import {
  ArrowDownOutlined,
  ArrowUpOutlined,
  MinusOutlined,
} from "@ant-design/icons";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import StableChartContainer from "./StableChartContainer";
import { kpiTrend } from "../utils/dashboardCharts";

const number = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 });

function TrendTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  return (
    <div className="kpi-chart-tooltip">
      <span className="kpi-chart-tooltip__label">Kỳ {row.period}</span>
      <strong>
        {number.format(row.value)} <small>/ 100 điểm</small>
      </strong>
      <span>KPI đã xác nhận</span>
    </div>
  );
}

/** Kết xuất thành phần giao diện và xử lý dữ liệu liên quan. */
export default function KpiTrendChart({ data = [] }) {
  const gradient = `kpi-trend-${useId().replace(/:/g, "")}`;
  const rows = kpiTrend(data);
  const latest = rows.at(-1);
  const previous = rows.at(-2);
  const delta = previous ? latest.value - previous.value : null;
  const direction =
    delta == null || delta === 0 ? "neutral" : delta > 0 ? "up" : "down";
  const ChangeIcon =
    direction === "up"
      ? ArrowUpOutlined
      : direction === "down"
        ? ArrowDownOutlined
        : MinusOutlined;
  return (
    <div className="kpi-chart kpi-trend">
      <div className="kpi-chart-summary">
        <div>
          <span className="kpi-chart-eyebrow">KPI kỳ gần nhất</span>
          <div className="kpi-chart-value">
            {latest ? number.format(latest.value) : "—"}
            <span>/ 100</span>
          </div>
        </div>
        <div className="kpi-trend-comparison">
          <span className={`kpi-chart-pill kpi-chart-pill--${direction}`}>
            {delta != null && <ChangeIcon />}
            {delta == null
              ? latest
                ? "1 kỳ dữ liệu"
                : "Chưa có dữ liệu"
              : `${delta > 0 ? "+" : ""}${number.format(delta)} điểm`}
          </span>
          <span className="kpi-trend-period">
            {delta != null
              ? "so với kỳ trước"
              : latest
                ? `Kỳ ${latest.period}`
                : "Chờ xác nhận KPI"}
          </span>
        </div>
      </div>
      {latest ? (
        <StableChartContainer height={220}>
          <AreaChart
            data={rows}
            margin={{ top: 18, right: 14, bottom: 0, left: -16 }}
            accessibilityLayer
          >
            <defs>
              <linearGradient id={gradient} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#c53746" stopOpacity={0.22} />
                <stop offset="100%" stopColor="#c53746" stopOpacity={0.015} />
              </linearGradient>
            </defs>
            <CartesianGrid
              stroke="#e9edf3"
              strokeDasharray="3 5"
              vertical={false}
            />
            <XAxis
              dataKey="label"
              axisLine={false}
              tickLine={false}
              minTickGap={18}
              tick={{ fill: "#8994a5", fontSize: 11 }}
              tickMargin={12}
              height={32}
            />
            <YAxis
              domain={[0, 100]}
              ticks={[0, 25, 50, 75, 100]}
              axisLine={false}
              tickLine={false}
              tick={{ fill: "#8994a5", fontSize: 11 }}
              width={48}
            />
            <Tooltip
              content={<TrendTooltip />}
              cursor={{ stroke: "#d9a0a7", strokeDasharray: "4 4" }}
            />
            <Area
              type="monotone"
              dataKey="value"
              name="Điểm KPI"
              stroke="#bd3442"
              fill={`url(#${gradient})`}
              strokeWidth={2.5}
              dot={{
                r: rows.length === 1 ? 5 : 3,
                fill: "#bd3442",
                stroke: "#fff",
                strokeWidth: 2,
              }}
              activeDot={{ r: 6, stroke: "#fff", strokeWidth: 3 }}
              isAnimationActive={false}
            />
          </AreaChart>
        </StableChartContainer>
      ) : (
        <div className="kpi-chart-empty">
          <span className="kpi-chart-empty__bars" aria-hidden="true">
            <i />
            <i />
            <i />
            <i />
            <i />
          </span>
          <strong>Chưa có điểm KPI đã xác nhận</strong>
          <span>Biểu đồ sẽ hiển thị khi có kết quả đánh giá.</span>
        </div>
      )}
    </div>
  );
}
