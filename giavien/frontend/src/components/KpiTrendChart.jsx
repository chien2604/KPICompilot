import {
  Area,
  AreaChart,
  CartesianGrid,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Empty } from "antd";
import StableChartContainer from "./StableChartContainer";

/** Kết xuất thành phần giao diện và xử lý dữ liệu liên quan. */
export default function KpiTrendChart({ data = [] }) {
  if (!data.length) {
    return (
      <Empty
        image={Empty.PRESENTED_IMAGE_SIMPLE}
        description="Chưa có dữ liệu KPI"
      />
    );
  }
  return (
    <StableChartContainer height={240}>
      <AreaChart data={data}>
        <CartesianGrid stroke="#e5e7eb" strokeDasharray="3 3" />
        <XAxis dataKey="month" />
        <YAxis domain={[50, 100]} />
        <Tooltip />
        <Area
          type="monotone"
          dataKey="value"
          stroke="#d31a1a"
          fill="#ffe7a3"
          fillOpacity={0.38}
          strokeWidth={2}
          isAnimationActive={false}
        />
      </AreaChart>
    </StableChartContainer>
  );
}
