import {
  Alert,
  Avatar,
  Button,
  Card,
  Col,
  Empty,
  List,
  Row,
  Spin,
  Typography,
} from "antd";
import {
  ApartmentOutlined,
  CalendarOutlined,
  CheckCircleOutlined,
  ClockCircleOutlined,
  DownOutlined,
  TeamOutlined,
  TrophyOutlined,
  UpOutlined,
  UserOutlined,
} from "@ant-design/icons";
import { useId, useState } from "react";
import OrgHeatmap from "./OrgHeatmap";
import StatCard from "./StatCard";

export function DashboardIntro({
  title,
  description,
  period,
  updating = false,
}) {
  const month = /^(\d{4})-(\d{2})$/.exec(period ?? "");
  return (
    <div className="page-intro">
      <div>
        <Typography.Title level={3}>{title}</Typography.Title>
        <Typography.Text>{description}</Typography.Text>
      </div>
      <span className="page-intro__period">
        <span
          className="dashboard-period-status"
          aria-label={updating ? "Đang cập nhật số liệu" : "Kỳ đánh giá"}
        >
          {updating ? <Spin size="small" /> : <CalendarOutlined />}
        </span>
        Kỳ đánh giá ·{" "}
        {month ? `Tháng ${Number(month[2])}/${month[1]}` : "Tháng hiện tại"}
      </span>
    </div>
  );
}

export function DashboardStats({ dashboard, unitCount }) {
  const personal = dashboard.scope === "personal";
  const department = dashboard.scope === "department";
  const completedPercent = dashboard.task_total
    ? Math.round((dashboard.task_completed / dashboard.task_total) * 100)
    : null;
  const overdue = dashboard.task_overdue > 0;
  const width = personal ? 8 : 6;
  return (
    <Row gutter={[16, 16]} className="dashboard-stat-row">
      {!personal && (
        <Col xs={24} sm={12} xl={width}>
          <StatCard
            title={department ? "Nhân sự đơn vị" : "Tổng cán bộ"}
            value={dashboard.total_users}
            icon={<TeamOutlined />}
            subtext={
              department
                ? "Trong phạm vi đơn vị"
                : unitCount == null
                  ? "Cơ cấu đơn vị bên dưới"
                  : `${unitCount} đơn vị trực thuộc`
            }
            tone="neutral"
          />
        </Col>
      )}
      <Col xs={24} sm={12} xl={width}>
        <StatCard
          title={
            personal
              ? "Điểm KPI cá nhân"
              : department
                ? "KPI trung bình đơn vị"
                : "KPI trung bình"
          }
          value={dashboard.avg_kpi}
          precision={1}
          suffix="/100"
          icon={personal ? <UserOutlined /> : <TrophyOutlined />}
          subtext={
            dashboard.avg_kpi == null
              ? "Chưa có điểm được xác nhận"
              : "Điểm KPI đã xác nhận trong kỳ"
          }
          progress={dashboard.avg_kpi}
          tone="blue"
        />
      </Col>
      <Col xs={24} sm={12} xl={width}>
        <StatCard
          title="Nhiệm vụ hoàn thành"
          value={dashboard.task_completed}
          suffix={`/${dashboard.task_total}`}
          icon={<CheckCircleOutlined />}
          subtext={
            completedPercent == null
              ? "Chưa có nhiệm vụ"
              : `${completedPercent}% tổng nhiệm vụ`
          }
          progress={completedPercent}
          tone="green"
        />
      </Col>
      <Col xs={24} sm={12} xl={width}>
        <StatCard
          title="Nhiệm vụ quá hạn"
          value={dashboard.task_overdue}
          icon={<ClockCircleOutlined />}
          subtext={overdue ? "Cần ưu tiên xử lý" : "Không có nhiệm vụ quá hạn"}
          tone={overdue ? "red" : "neutral"}
        />
      </Col>
    </Row>
  );
}

function RankingCard({ users = [], support = false }) {
  const Icon = support ? TeamOutlined : TrophyOutlined;
  return (
    <Card
      className={`dashboard-ranking-card${support ? " dashboard-ranking-card--support" : ""}`}
      title={
        <div className="dashboard-chart-heading">
          <span className="dashboard-chart-heading__icon" aria-hidden="true">
            <Icon />
          </span>
          <div className="dashboard-chart-heading__text">
            <strong>
              {support ? "Nhân sự cần hỗ trợ" : "Top 5 KPI cao nhất"}
            </strong>
            <small>
              {support
                ? "5 điểm KPI thấp nhất · Ưu tiên theo dõi, hỗ trợ"
                : "Điểm KPI đã xác nhận · Từ cao đến thấp"}
            </small>
          </div>
        </div>
      }
    >
      <List
        dataSource={users ?? []}
        rowKey="user_id"
        locale={{
          emptyText: (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description="Chưa có điểm KPI được xác nhận trong kỳ"
            />
          ),
        }}
        renderItem={(item, index) => {
          const name = item.full_name?.trim() || "Chưa có tên";
          const initials = name
            .split(/\s+/)
            .slice(-2)
            .map((word) => word[0])
            .join("");
          const score = item.score == null ? null : Number(item.score);
          const hasScore = score != null && Number.isFinite(score);
          return (
            <List.Item className="dashboard-ranking-row">
              <span
                className="dashboard-ranking-row__order"
                aria-label={`Vị trí ${index + 1}`}
              >
                {String(index + 1).padStart(2, "0")}
              </span>
              <Avatar className="dashboard-ranking-row__avatar" size={34}>
                {initials}
              </Avatar>
              <div className="dashboard-ranking-row__details">
                <div className="dashboard-ranking-row__line">
                  <span className="dashboard-ranking-row__name" title={name}>
                    {name}
                  </span>
                  <span className="dashboard-ranking-row__score">
                    <strong>
                      {hasScore
                        ? score.toLocaleString("vi-VN", {
                            maximumFractionDigits: 1,
                          })
                        : "—"}
                    </strong>
                    <small>/100</small>
                  </span>
                </div>
                <div
                  className="dashboard-ranking-row__track"
                  aria-hidden="true"
                >
                  <span
                    style={{
                      width: `${hasScore ? Math.min(100, Math.max(0, score)) : 0}%`,
                    }}
                  />
                </div>
              </div>
            </List.Item>
          );
        }}
      />
    </Card>
  );
}

export function DashboardRankings({ dashboard }) {
  return (
    <Row
      gutter={[16, 16]}
      className="dashboard-equal-row dashboard-ranking-row-group"
    >
      <Col xs={24} lg={12}>
        <RankingCard users={dashboard.top_users} />
      </Col>
      <Col xs={24} lg={12}>
        <RankingCard users={dashboard.low_users} support />
      </Col>
    </Row>
  );
}

export function DashboardOrganization({
  dashboard,
  organization,
  loading,
  error,
  onRetry,
}) {
  const [expanded, setExpanded] = useState(true);
  const panelId = useId();
  return (
    <Card
      className={`organization-card dashboard-organization-card${expanded ? "" : " dashboard-organization-card--collapsed"}`}
      title={
        <div className="dashboard-chart-heading">
          <span className="dashboard-chart-heading__icon" aria-hidden="true">
            <ApartmentOutlined />
          </span>
          <div className="dashboard-chart-heading__text">
            <strong>Cơ cấu cán bộ, công chức, viên chức</strong>
            <small>
              {dashboard.kpi_eligible_users}/{dashboard.total_users} người thuộc
              phạm vi KPI
            </small>
          </div>
        </div>
      }
      extra={
        <Button
          type="text"
          className="dashboard-organization-toggle"
          icon={expanded ? <UpOutlined /> : <DownOutlined />}
          onClick={() => setExpanded((value) => !value)}
          aria-expanded={expanded}
          aria-controls={panelId}
        >
          {expanded ? "Thu gọn" : "Mở rộng"}
        </Button>
      }
    >
      <div id={panelId} hidden={!expanded}>
        {error && (
          <Alert
            type="warning"
            showIcon
            message="Chưa cập nhật được cơ cấu đơn vị."
            action={
              <Button size="small" onClick={onRetry}>
                Thử lại
              </Button>
            }
            style={{ marginBottom: organization ? 12 : 0 }}
          />
        )}
        {organization ? (
          <OrgHeatmap {...organization} compact />
        ) : loading ? (
          <div className="dashboard-organization-loading">
            <Spin size="small" />
            <span>Đang tải cơ cấu đơn vị…</span>
          </div>
        ) : null}
      </div>
    </Card>
  );
}
