import { Alert, Button, Card, Col, Empty, Row, Space, Spin } from "antd";
import { PieChartOutlined, LineChartOutlined } from "@ant-design/icons";
import { useEffect } from "react";
import { useDashboardData } from "../contexts/DashboardDataContext";
import KpiDonutChart from "../components/KpiDonutChart";
import KpiTrendChart from "../components/KpiTrendChart";
import {
  DashboardIntro,
  DashboardStats,
  DashboardRankings,
  DashboardOrganization,
} from "../components/DashboardOverview";
import "../styles/dashboard-charts.css";
import "../styles/dashboard-overview.css";

function DashboardChartCard({ title, trend = false, children }) {
  const Icon = trend ? LineChartOutlined : PieChartOutlined;
  return (
    <Card
      className="dashboard-chart-card"
      title={
        <div className="dashboard-chart-heading">
          <span
            className={`dashboard-chart-heading__icon${trend ? " dashboard-chart-heading__icon--trend" : ""}`}
            aria-hidden="true"
          >
            <Icon />
          </span>
          <div className="dashboard-chart-heading__text">
            <strong>{title}</strong>
            <small>
              {trend
                ? "Điểm KPI đã xác nhận theo kỳ"
                : "Phân bố nhiệm vụ theo trạng thái"}
            </small>
          </div>
        </div>
      }
    >
      {children}
    </Card>
  );
}

function DashboardCharts({ dashboard, personal = false, department = false }) {
  return (
    <Row gutter={[16, 16]} className="dashboard-equal-row">
      <Col xs={24} lg={12}>
        <DashboardChartCard
          title={
            personal
              ? "Tiến độ công việc cá nhân"
              : department
                ? "Trạng thái nhiệm vụ đơn vị"
                : "Trạng thái nhiệm vụ"
          }
        >
          <KpiDonutChart data={dashboard.task_status} />
        </DashboardChartCard>
      </Col>
      <Col xs={24} lg={12}>
        <DashboardChartCard
          title={
            personal
              ? "Xu hướng KPI cá nhân"
              : department
                ? "Xu hướng KPI đơn vị"
                : "Xu hướng KPI toàn tổ chức"
          }
          trend
        >
          <KpiTrendChart data={dashboard.kpi_trend} />
        </DashboardChartCard>
      </Col>
    </Row>
  );
}

function OrganizationDashboard({
  dashboard,
  organization,
  refreshing,
  organizationLoading,
  organizationError,
  refreshOrganization,
}) {
  const unitCount =
    organization?.departments.filter((item) =>
      ["LEADERSHIP", "UNIT"].includes(item.unit_type),
    ).length ?? null;
  return (
    <Space
      direction="vertical"
      size={20}
      className="page dashboard-page"
      style={{ width: "100%" }}
    >
      <DashboardIntro
        title="Tổng quan UBND phường Gia Viên"
        description="Theo dõi tiến độ công việc và chất lượng phục vụ người dân"
        period={dashboard.period_month}
        updating={refreshing}
      />
      <div className="gov-motto-banner">
        <span className="gov-motto-banner__seal" aria-hidden="true">
          ★
        </span>
        <div>
          <strong>KỶ CƯƠNG · TRÁCH NHIỆM · HIỆU QUẢ · PHỤC VỤ NHÂN DÂN</strong>
          <span>
            Xây dựng Gia Viên phát triển bền vững, văn minh, giàu bản sắc
          </span>
        </div>
      </div>
      <DashboardStats dashboard={dashboard} unitCount={unitCount} />
      <DashboardCharts dashboard={dashboard} />
      <DashboardRankings dashboard={dashboard} />
      <DashboardOrganization
        dashboard={dashboard}
        organization={organization}
        loading={organizationLoading}
        error={organizationError}
        onRetry={refreshOrganization}
      />
    </Space>
  );
}

function DepartmentDashboard({ dashboard, refreshing }) {
  return (
    <Space
      direction="vertical"
      size={20}
      className="page dashboard-page"
      style={{ width: "100%" }}
    >
      <DashboardIntro
        title={`Tổng quan ${dashboard.department_name || "đơn vị"}`}
        description="Theo dõi tiến độ nhiệm vụ và kết quả KPI của đơn vị"
        period={dashboard.period_month}
        updating={refreshing}
      />
      <DashboardStats dashboard={dashboard} />
      <DashboardCharts dashboard={dashboard} department />
      <DashboardRankings dashboard={dashboard} />
    </Space>
  );
}

function PersonalDashboard({ dashboard, refreshing }) {
  return (
    <Space
      direction="vertical"
      size={20}
      className="page dashboard-page"
      style={{ width: "100%" }}
    >
      <DashboardIntro
        title="Tổng quan cá nhân"
        description="Theo dõi tiến độ công việc và kết quả KPI của bạn"
        period={dashboard.period_month}
        updating={refreshing}
      />
      <DashboardStats dashboard={dashboard} />
      <DashboardCharts dashboard={dashboard} personal />
    </Space>
  );
}

/** Kết xuất thành phần giao diện và xử lý dữ liệu liên quan. */
export default function DashboardPage() {
  const {
    data,
    organization,
    refreshing,
    organizationLoading,
    error,
    organizationError,
    refresh,
    refreshOrganization,
  } = useDashboardData();

  useEffect(() => {
    refresh();
  }, [refresh]);

  if (!data && !error) {
    return (
      <div
        style={{
          display: "flex",
          justifyContent: "center",
          alignItems: "center",
          height: "60vh",
        }}
      >
        <Spin size="large" />
      </div>
    );
  }

  if (!data) {
    return (
      <Empty description="Không thể tải dữ liệu Tổng quan">
        <Button onClick={refresh}>Thử lại</Button>
      </Empty>
    );
  }

  const dashboard = data;

  return (
    <>
      {error && (
        <Alert
          type="warning"
          showIcon
          message="Chưa cập nhật được số liệu. Đang hiển thị dữ liệu đã tải trước đó."
          action={
            <Button size="small" onClick={refresh}>
              Thử lại
            </Button>
          }
          style={{ marginBottom: 16 }}
        />
      )}
      {dashboard.scope === "personal" ? (
        <PersonalDashboard dashboard={dashboard} refreshing={refreshing} />
      ) : dashboard.scope === "department" ? (
        <DepartmentDashboard dashboard={dashboard} refreshing={refreshing} />
      ) : (
        <OrganizationDashboard
          dashboard={dashboard}
          organization={organization}
          refreshing={refreshing}
          organizationLoading={organizationLoading}
          organizationError={organizationError}
          refreshOrganization={refreshOrganization}
        />
      )}
    </>
  );
}
