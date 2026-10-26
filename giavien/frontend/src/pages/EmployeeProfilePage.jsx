import {
  Alert,
  Avatar,
  Button,
  DatePicker,
  Empty,
  Progress,
  Result,
  Skeleton,
  Spin,
  Tabs,
  Tag,
} from "antd";
import {
  BankOutlined,
  CheckCircleOutlined,
  ClockCircleOutlined,
  FileTextOutlined,
  IdcardOutlined,
  MailOutlined,
  PhoneOutlined,
  SafetyCertificateOutlined,
  TeamOutlined,
  TrophyOutlined,
  UserOutlined,
  WarningOutlined,
} from "@ant-design/icons";
import { useEffect, useMemo, useState } from "react";
import dayjs from "dayjs";
import { useNavigate, useParams } from "react-router-dom";
import { kpiApi } from "../api/kpiApi";
import TaskTable from "../components/TaskTable";
import {
  formatDate,
  kpiTemplateLabel,
  organizationRoleLabel,
  riskLevelLabel,
} from "../utils/formatters";
import "../styles/employee-profile.css";

const TASK_STATES = [
  { value: "VERIFIED", label: "Hoàn thành", icon: CheckCircleOutlined },
  {
    value: "SUBMITTED",
    label: "Chờ xác minh",
    icon: SafetyCertificateOutlined,
  },
  { value: "IN_PROGRESS", label: "Đang thực hiện", icon: ClockCircleOutlined },
  { value: "NOT_STARTED", label: "Chưa bắt đầu", icon: FileTextOutlined },
  { value: "OVERDUE", label: "Quá hạn", icon: WarningOutlined },
];
const SCORE_STATUS = {
  DRAFT: "Bản nháp",
  PENDING_CONFIRMATION: "Chờ xác nhận",
  CONFIRMED: "Đã xác nhận",
};

function InfoGroup({ title, icon, items, className = "" }) {
  return (
    <section className={`employee-profile__info-group ${className}`}>
      <h2>
        {icon}
        {title}
      </h2>
      <dl className="employee-profile__fields">
        {items.map(([label, value]) => (
          <div className="employee-profile__field" key={label}>
            <dt>{label}</dt>
            <dd>{value || "Chưa cập nhật"}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function KpiScoreCard({ score, month }) {
  if (score?.total_score == null) {
    return (
      <div className="employee-profile__empty">
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description={`Chưa có điểm KPI tháng ${month.format("MM/YYYY")}`}
        />
        <p>Kết quả sẽ hiển thị khi điểm KPI của kỳ này được cập nhật.</p>
      </div>
    );
  }
  const numericScore = Number(score.total_score);
  const confirmed = score.score_status === "CONFIRMED";
  const scoreColor = numericScore < 70 ? "#dc2626" : "#2563eb";
  return (
    <div className="employee-profile__score-card">
      <div className="employee-profile__score-circle">
        <Progress
          type="circle"
          size={136}
          percent={Math.min(100, Math.max(0, numericScore))}
          strokeWidth={7}
          strokeColor={scoreColor}
          trailColor="#edf2f7"
          format={() => (
            <div className="employee-profile__score-number">
              <strong style={{ color: scoreColor }}>
                {numericScore.toLocaleString("vi-VN", {
                  maximumFractionDigits: 2,
                })}
              </strong>
              <span>/ 100 điểm</span>
            </div>
          )}
        />
        <span>Điểm KPI tổng hợp</span>
      </div>
      <dl className="employee-profile__score-details">
        <div>
          <dt>Mức đánh giá</dt>
          <dd>
            {score.reference_level ||
              score.classification ||
              "Chưa có đánh giá"}
          </dd>
        </div>
        <div>
          <dt>Trạng thái xác nhận</dt>
          <dd>
            <Tag
              className={`employee-profile__chip ${confirmed ? "is-confirmed" : ""}`}
            >
              {confirmed ? <CheckCircleOutlined /> : <ClockCircleOutlined />}
              {SCORE_STATUS[score.score_status] || "Chưa xác định"}
            </Tag>
            {confirmed && score.confirmed_at && (
              <span className="employee-profile__confirmed-date">
                Ngày {formatDate(score.confirmed_at)}
              </span>
            )}
          </dd>
        </div>
        <div>
          <dt>Mức rủi ro</dt>
          <dd
            className={
              score.risk_level === "HIGH" ? "employee-profile__warning" : ""
            }
          >
            {riskLevelLabel[score.risk_level] ||
              score.risk_level ||
              "Chưa đánh giá"}
          </dd>
        </div>
      </dl>
    </div>
  );
}

export default function EmployeeProfilePage() {
  const { userId } = useParams();
  const navigate = useNavigate();
  const [profile, setProfile] = useState(null);
  const [score, setScore] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);
  const [scoreLoading, setScoreLoading] = useState(false);
  const [scoreError, setScoreError] = useState(false);
  const [scoreReload, setScoreReload] = useState(0);
  const [taskFilter, setTaskFilter] = useState(null);
  const [selectedMonth, setSelectedMonth] = useState(dayjs());

  useEffect(() => {
    let active = true;
    setLoading(true);
    setLoadError(null);
    setProfile(null);
    setScore(null);
    setTaskFilter(null);
    kpiApi
      .profile(userId)
      .then((data) => {
        if (active) setProfile(data);
      })
      .catch((error) => {
        if (!active) return;
        const status = error.response?.status;
        if (status === 403) {
          setLoadError({
            status: "403",
            title: "Không thể xem hồ sơ",
            message:
              "Đồng chí chỉ được xem hồ sơ bản thân hoặc cán bộ thuộc phạm vi được phân quyền.",
          });
        } else if (status === 404) {
          setLoadError({
            status: "404",
            title: "Không tìm thấy hồ sơ",
            message: "Hồ sơ cán bộ không tồn tại hoặc đã bị xóa.",
          });
        } else {
          setLoadError({
            status: "error",
            title: "Không tải được hồ sơ",
            message: "Đã xảy ra lỗi khi tải hồ sơ. Vui lòng thử lại sau.",
          });
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [userId]);

  useEffect(() => {
    if (!profile || String(profile.user?.id) !== String(userId)) return;
    let active = true;
    setScore(null);
    setScoreError(false);
    setScoreLoading(true);
    kpiApi
      .score(userId, selectedMonth.format("YYYY-MM"))
      .then((data) => {
        if (active) setScore(data);
      })
      .catch((error) => {
        if (active && error.response?.status !== 404) setScoreError(true);
      })
      .finally(() => {
        if (active) setScoreLoading(false);
      });
    return () => {
      active = false;
    };
  }, [profile, userId, selectedMonth, scoreReload]);

  const tasks = useMemo(() => profile?.tasks || [], [profile]);
  const taskCounts = useMemo(() => {
    const counts = {};
    for (const task of tasks)
      counts[task.status] = (counts[task.status] || 0) + 1;
    return counts;
  }, [tasks]);
  const filteredTasks = useMemo(
    () =>
      taskFilter ? tasks.filter((task) => task.status === taskFilter) : tasks,
    [tasks, taskFilter],
  );

  if (loading) {
    return (
      <div
        className="page employee-profile"
        aria-label="Đang tải hồ sơ"
        aria-busy="true"
      >
        <Skeleton active avatar paragraph={{ rows: 5 }} />
      </div>
    );
  }
  if (loadError) {
    return (
      <Result
        status={loadError.status}
        title={loadError.title}
        subTitle={loadError.message}
        extra={
          <Button type="primary" onClick={() => navigate("/heatmap")}>
            Quay lại Heatmap
          </Button>
        }
      />
    );
  }
  if (!profile) return <Empty description="Không có dữ liệu hồ sơ" />;

  const { user } = profile;
  const infoTab = (
    <div className="employee-profile__info-grid">
      <InfoGroup
        title="Cá nhân"
        icon={<UserOutlined />}
        items={[
          [
            user.date_of_birth ? "Ngày sinh" : "Năm sinh",
            user.date_of_birth
              ? formatDate(user.date_of_birth)
              : user.birth_year,
          ],
          ["Dân tộc", user.ethnicity],
          ["Ngày vào Đảng", user.party_joined_date],
        ]}
      />
      <InfoGroup
        title="Công tác"
        icon={<BankOutlined />}
        items={[
          [
            "Vai trò",
            organizationRoleLabel[user.organization_role] ||
              user.organization_role,
          ],
          [
            "Nhóm KPI",
            kpiTemplateLabel[user.kpi_role_template] || user.kpi_role_template,
          ],
          [
            "Lĩnh vực phụ trách",
            (user.work_areas || []).map((area) => area.area_name).join(", ") ||
              user.source_work_area,
          ],
        ]}
      />
      <InfoGroup
        title="Trình độ"
        icon={<SafetyCertificateOutlined />}
        className="employee-profile__qualifications"
        items={[
          ["Giáo dục phổ thông", user.general_education],
          ["Chuyên môn", user.professional_qualification],
          ["Lý luận chính trị", user.political_theory],
        ]}
      />
    </div>
  );
  const kpiTab = (
    <section
      className="employee-profile__panel"
      aria-label="Kết quả KPI theo tháng"
    >
      <div className="employee-profile__section-heading">
        <div>
          <h2>Kết quả KPI</h2>
          <p>Theo kỳ đánh giá hàng tháng</p>
        </div>
        <label className="employee-profile__month-picker">
          <span>Tháng đánh giá</span>
          <DatePicker
            picker="month"
            value={selectedMonth}
            onChange={(value) => value && setSelectedMonth(value)}
            format="MM/YYYY"
            allowClear={false}
            inputReadOnly
            aria-label="Tháng đánh giá"
          />
        </label>
      </div>
      {scoreLoading ? (
        <div className="employee-profile__score-loading" role="status">
          <Spin />
          <span>Đang tải điểm KPI…</span>
        </div>
      ) : scoreError ? (
        <Alert
          type="error"
          showIcon
          message="Không tải được điểm KPI"
          description="Vui lòng thử lại để xem kết quả của tháng đã chọn."
          action={
            <Button
              size="small"
              onClick={() => setScoreReload((value) => value + 1)}
            >
              Thử lại
            </Button>
          }
        />
      ) : (
        <KpiScoreCard score={score} month={selectedMonth} />
      )}
    </section>
  );
  const taskTab = (
    <div className="employee-profile__tasks">
      <div
        className="employee-profile__task-stats"
        aria-label="Thống kê trạng thái nhiệm vụ"
      >
        {[
          { value: null, label: "Tổng nhiệm vụ", icon: FileTextOutlined },
          ...TASK_STATES,
        ].map(({ value, label, icon: Icon }) => (
          <div
            key={value || "all"}
            className={`employee-profile__stat ${value === "OVERDUE" ? "employee-profile__stat--overdue" : ""}`}
          >
            <Icon />
            <strong>{value ? taskCounts[value] || 0 : tasks.length}</strong>
            <span>{label}</span>
          </div>
        ))}
      </div>
      <section
        className="employee-profile__panel"
        aria-label="Danh sách nhiệm vụ"
      >
        <div className="employee-profile__section-heading">
          <div>
            <h2>Nhiệm vụ liên quan</h2>
            <p>Nhiệm vụ hoàn thành được tính khi đã xác minh kết quả.</p>
          </div>
          <span className="employee-profile__result-count" role="status">
            {filteredTasks.length} / {tasks.length} nhiệm vụ
          </span>
        </div>
        <div
          className="employee-profile__filters"
          role="group"
          aria-label="Lọc trạng thái nhiệm vụ"
        >
          {[{ value: null, label: "Tất cả" }, ...TASK_STATES].map(
            ({ value, label }) => (
              <button
                type="button"
                key={value || "all"}
                aria-pressed={taskFilter === value}
                className={`employee-profile__filter ${value === "OVERDUE" ? "employee-profile__filter--overdue" : ""}`}
                onClick={() => setTaskFilter(value)}
              >
                {label}
                <span>{value ? taskCounts[value] || 0 : tasks.length}</span>
              </button>
            ),
          )}
        </div>
        <TaskTable data={filteredTasks} />
      </section>
    </div>
  );
  return (
    <div className="page employee-profile">
      <div className="employee-profile__intro">
        <h1>Hồ sơ cán bộ</h1>
        <p>Thông tin công tác, kết quả KPI và tiến độ nhiệm vụ</p>
      </div>
      <section
        className="employee-profile__header profile-avatar-card"
        aria-label="Thông tin tổng quan cán bộ"
      >
        <Avatar
          size={72}
          src={user.avatar_url}
          icon={<UserOutlined />}
          className="employee-profile__avatar"
        />
        <div className="employee-profile__identity">
          <h2>{user.full_name}</h2>
          <div className="employee-profile__position">
            {user.position_title || "Chưa cập nhật chức vụ"}
          </div>
          <div className="employee-profile__department">
            <BankOutlined />
            {user.department || "Chưa cập nhật đơn vị"}
          </div>
          <div className="employee-profile__contacts">
            <span>
              <MailOutlined />
              {user.email ? (
                <a href={`mailto:${user.email}`}>{user.email}</a>
              ) : (
                "Chưa có email"
              )}
            </span>
            <span>
              <PhoneOutlined />
              {user.phone_number ? (
                <a href={`tel:${user.phone_number}`}>{user.phone_number}</a>
              ) : (
                "Chưa có số điện thoại"
              )}
            </span>
          </div>
        </div>
        <Tag
          className={`employee-profile__chip employee-profile__scope ${user.is_kpi_eligible ? "is-eligible" : ""}`}
        >
          <SafetyCertificateOutlined />
          {user.is_kpi_eligible
            ? "Thuộc phạm vi KPI"
            : "Chưa thuộc phạm vi KPI"}
        </Tag>
      </section>
      <Tabs
        className="employee-profile__tabs"
        defaultActiveKey="information"
        items={[
          {
            key: "information",
            label: "Thông tin",
            icon: <IdcardOutlined />,
            children: infoTab,
          },
          {
            key: "kpi",
            label: "KPI",
            icon: <TrophyOutlined />,
            children: kpiTab,
          },
          {
            key: "tasks",
            label: "Nhiệm vụ",
            icon: <TeamOutlined />,
            children: taskTab,
          },
        ]}
      />
    </div>
  );
}
