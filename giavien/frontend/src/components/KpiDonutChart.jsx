import { Cell, Pie, PieChart, Tooltip } from "recharts";
import StableChartContainer from "./StableChartContainer";
import { taskDistribution } from "../utils/dashboardCharts";

const number = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 });

function DistributionTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  return (
    <div className="kpi-chart-tooltip">
      <span className="kpi-chart-tooltip__label">{row.name}</span>
      <strong>{number.format(row.value)} nhiệm vụ</strong>
      <span>{number.format(row.percent)}% tổng số nhiệm vụ</span>
    </div>
  );
}

/** Kết xuất thành phần giao diện và xử lý dữ liệu liên quan. */
export default function KpiDonutChart({ data = {} }) {
  const { rows, total, completed, completionRate } = taskDistribution(data);
  const segments = total
    ? rows.filter((row) => row.value > 0)
    : [{ key: "empty", name: "Chưa có nhiệm vụ", value: 1, color: "#edf1f6" }];

  return (
    <div className="kpi-chart kpi-distribution">
      <div className="kpi-chart-summary">
        <div>
          <span className="kpi-chart-eyebrow">Tỷ lệ hoàn thành</span>
          <div className="kpi-chart-value">
            {number.format(completionRate)}
            <span>%</span>
          </div>
        </div>
        <span className="kpi-chart-pill">
          {number.format(completed)} / {number.format(total)} nhiệm vụ
        </span>
      </div>
      <div className="donut-chart-wrap">
        <div
          className="donut-chart-main"
          role="img"
          aria-label={`Phân bố ${total} nhiệm vụ, ${completed} hoàn thành`}
        >
          <StableChartContainer height={220}>
            <PieChart>
              <Pie
                data={segments}
                innerRadius="72%"
                outerRadius="94%"
                isAnimationActive={false}
                paddingAngle={segments.length > 1 ? 3 : 0}
                cornerRadius={5}
                stroke="none"
                dataKey="value"
                nameKey="name"
                startAngle={90}
                endAngle={-270}
              >
                {segments.map((entry) => (
                  <Cell key={entry.key} fill={entry.color} />
                ))}
              </Pie>
              {total > 0 && (
                <Tooltip content={<DistributionTooltip />} cursor={false} />
              )}
            </PieChart>
          </StableChartContainer>

          {/* Tổng số ở giữa */}
          <div className="donut-chart-center" aria-hidden="true">
            <span className="donut-chart-center__total">
              {number.format(total)}
            </span>
            <span className="donut-chart-center__label">nhiệm vụ</span>
          </div>
        </div>

        {/* Legend bên ngoài */}
        <div
          className="donut-chart-legend"
          aria-label="Chú giải trạng thái nhiệm vụ"
        >
          {rows.map((entry) => (
            <div key={entry.key} className="donut-chart-legend__item">
              <span
                className="donut-chart-legend__dot"
                style={{ background: entry.color }}
              />
              <span className="donut-chart-legend__name">{entry.name}</span>
              <span className="donut-chart-legend__numbers">
                <strong className="donut-chart-legend__value">
                  {number.format(entry.value)}
                </strong>
                <span className="donut-chart-legend__percent">
                  {number.format(entry.percent)}%
                </span>
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
