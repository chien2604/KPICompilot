import {
  Alert,
  Avatar,
  Button,
  Drawer,
  Empty,
  InputNumber,
  Progress,
  Select,
  Tag,
} from "antd";
import {
  CalendarOutlined,
  CheckCircleOutlined,
  ClockCircleOutlined,
  EditOutlined,
  FileTextOutlined,
  SafetyCertificateOutlined,
  TeamOutlined,
  UserOutlined,
} from "@ant-design/icons";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import StatusTag from "./StatusTag";
import {
  progressValue,
  taskDateTime,
  taskPermissions,
  taskProgress,
  taskStatusOptions,
} from "../utils/taskDetails";
import "../styles/task-detail.css";

const PRIORITIES = {
  HIGH: "Ưu tiên cao",
  MEDIUM: "Ưu tiên trung bình",
  LOW: "Ưu tiên thấp",
};
const STAGES = [
  "Chưa bắt đầu",
  "Đang thực hiện",
  "Chờ xác minh",
  "Đã xác minh",
];
const STAGE_INDEX = {
  NOT_STARTED: 0,
  IN_PROGRESS: 1,
  OVERDUE: 1,
  SUBMITTED: 2,
  VERIFIED: 3,
};

function DetailField({ label, children }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{children ?? "Chưa cập nhật"}</dd>
    </div>
  );
}

export default function TaskDetailDrawer({
  task,
  open,
  onClose,
  currentUserId,
  onStatusChange,
  onEditTask,
  canScore = false,
  assignableUserIds = new Set(),
  onScoreAssignment,
}) {
  const navigate = useNavigate();
  const { mine, canUpdate, canEdit } = taskPermissions(
    task || {},
    currentUserId,
  );
  const [status, setStatus] = useState("NOT_STARTED");
  const [progress, setProgress] = useState(0);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    setStatus(mine?.status || "NOT_STARTED");
    setProgress(progressValue(mine?.progress_percent) ?? 0);
    setError(null);
  }, [task?.id, mine?.status, mine?.progress_percent, open]);

  if (!task) return null;
  const assignees = task.assignees || [];
  const overallProgress = taskProgress(task);
  const verified = assignees.filter(
    (item) => item.status === "VERIFIED",
  ).length;
  const activeStage = STAGE_INDEX[task.status] ?? 0;
  const overdue = task.status === "OVERDUE";
  const editable = canUpdate && Boolean(onStatusChange);
  const changed =
    mine &&
    (status !== mine.status ||
      progress !== progressValue(mine.progress_percent));

  const saveProgress = async () => {
    setSaving(true);
    setError(null);
    try {
      await onStatusChange(task.id, { status, progress_percent: progress });
    } catch (failure) {
      const detail = failure.response?.data?.detail;
      setError(
        typeof detail === "string"
          ? detail
          : "Không lưu được tiến độ. Vui lòng thử lại.",
      );
    } finally {
      setSaving(false);
    }
  };
  const changeStatus = (value) => {
    setStatus(value);
    if (value === "NOT_STARTED") setProgress(0);
    if (value === "SUBMITTED") setProgress(100);
  };
  const viewEvidence = () => {
    onClose();
    navigate(`/evidences?task_id=${task.id}`);
  };

  return (
    <Drawer
      open={open}
      onClose={onClose}
      width={880}
      rootClassName="task-detail-drawer"
      title={
        <div className="task-detail__drawer-title">
          <FileTextOutlined />
          <span>
            Chi tiết nhiệm vụ
            <small>Thông tin, tiến độ và kết quả thực hiện</small>
          </span>
        </div>
      }
      footer={
        <div className="task-detail__footer">
          <Button onClick={onClose}>Đóng</Button>
          <div>
            {canEdit && onEditTask && (
              <Button
                icon={<EditOutlined />}
                onClick={() => {
                  onEditTask(task);
                  onClose();
                }}
              >
                Sửa nhiệm vụ
              </Button>
            )}
            <Button
              type="primary"
              icon={<FileTextOutlined />}
              onClick={viewEvidence}
            >
              {editable ? "Xem / nộp minh chứng" : "Xem minh chứng"}
            </Button>
          </div>
        </div>
      }
    >
      <div className="task-detail">
        <section className="task-detail__hero">
          <div className="task-detail__chips">
            <span className="task-detail__code">
              {task.work_catalog_code || `Nhiệm vụ #${task.id}`}
            </span>
            <StatusTag status={task.status} />
            {task.priority && (
              <Tag className="task-detail__priority">
                {PRIORITIES[task.priority] || task.priority}
              </Tag>
            )}
          </div>
          <h1>{task.title}</h1>
          <div
            className="task-detail__workflow"
            aria-label="Các bước thực hiện nhiệm vụ"
          >
            {STAGES.map((label, index) => (
              <div
                key={label}
                className={`${index < activeStage ? "is-done" : ""} ${index === activeStage ? "is-current" : ""} ${overdue && index === activeStage ? "is-overdue" : ""}`}
                aria-current={index === activeStage ? "step" : undefined}
              >
                <span>
                  {index < activeStage ? <CheckCircleOutlined /> : index + 1}
                </span>
                <strong>{label}</strong>
              </div>
            ))}
          </div>
          <p className="task-detail__hint">
            {overdue
              ? "Đã quá hạn xử lý; vẫn còn phần việc chưa gửi xác minh."
              : task.status === "VERIFIED"
                ? "Kết quả của tất cả người thực hiện đã được xác minh. Chất lượng được đánh giá riêng bên dưới."
                : "Nộp đủ sản phẩm để chuyển chờ xác minh. Hoàn thành khi tất cả kết quả đã được xác minh."}
          </p>
        </section>

        <div className="task-detail__metrics">
          <div className={overdue ? "is-overdue" : ""}>
            <CalendarOutlined />
            <span>Hạn xử lý</span>
            <strong>
              {task.deadline ? taskDateTime(task.deadline) : "Chưa có hạn"}
            </strong>
          </div>
          <div>
            <ClockCircleOutlined />
            <span>Tiến độ tổng hợp</span>
            <strong>
              {overallProgress == null
                ? "Chưa cập nhật"
                : `${overallProgress}%`}
            </strong>
            {overallProgress != null && (
              <Progress
                percent={overallProgress}
                showInfo={false}
                size="small"
                strokeColor={overdue ? "#dc2626" : "#2563eb"}
              />
            )}
          </div>
          <div>
            <TeamOutlined />
            <span>Đã xác minh</span>
            <strong>
              {verified}
              <small> / {assignees.length} người</small>
            </strong>
          </div>
          <div>
            <FileTextOutlined />
            <span>Minh chứng liên quan</span>
            <strong>
              {task.evidence_count ?? 0}
              <small> mục</small>
            </strong>
          </div>
        </div>

        <section className="task-detail__section">
          <h2>
            <FileTextOutlined />
            Nội dung nhiệm vụ
          </h2>
          <p className="task-detail__description">
            {task.description || "Chưa có mô tả nhiệm vụ."}
          </p>
          {task.expected_output && (
            <div className="task-detail__expected">
              <span>Sản phẩm đầu ra cần nộp</span>
              <p>{task.expected_output}</p>
            </div>
          )}
          <dl className="task-detail__fields">
            <DetailField label="Danh mục công việc">
              {task.catalog_name}
            </DetailField>
            <DetailField label="Hệ số quy đổi">
              {task.conversion_factor}
            </DetailField>
            <DetailField label="Nhóm phức tạp">
              {task.complexity_group}
            </DetailField>
            <DetailField label="Vị trí thực hiện">
              {task.position_scope}
            </DetailField>
            <DetailField label="Ngày tạo">
              {taskDateTime(task.created_at)}
            </DetailField>
            <DetailField label="Cập nhật gần nhất">
              {taskDateTime(task.updated_at)}
            </DetailField>
          </dl>
        </section>

        {editable && (
          <section className="task-detail__section task-detail__update">
            <h2>
              <EditOutlined />
              Cập nhật phần việc của bạn
            </h2>
            <p className="task-detail__hint">
              Trạng thái và tiến độ dưới đây chỉ áp dụng cho phân công của bạn.
              Quá hạn được xác định tự động theo hạn xử lý.
            </p>
            <div className="task-detail__update-form">
              <label>
                <span>Trạng thái thực hiện</span>
                <Select
                  aria-label="Trạng thái phần việc của bạn"
                  value={status}
                  disabled={saving}
                  onChange={changeStatus}
                  options={taskStatusOptions.map((item) => ({
                    ...item,
                    disabled:
                      item.value === "SUBMITTED" &&
                      !(mine.submitted_output_count > 0),
                  }))}
                />
              </label>
              <label>
                <span>Tiến độ thực tế</span>
                <InputNumber
                  aria-label="Tiến độ thực tế"
                  value={progress}
                  min={0}
                  max={100}
                  addonAfter="%"
                  disabled={saving || status !== "IN_PROGRESS"}
                  onChange={setProgress}
                />
              </label>
              <Button
                type="primary"
                loading={saving}
                disabled={!changed || progress == null}
                onClick={saveProgress}
              >
                Lưu tiến độ
              </Button>
            </div>
            {!(mine.submitted_output_count > 0) && (
              <p className="task-detail__hint">
                Cần nộp ít nhất một sản phẩm tại mục Minh chứng để chuyển chờ
                xác minh.
              </p>
            )}
            {error && <Alert type="error" showIcon message={error} />}
          </section>
        )}

        <section className="task-detail__section">
          <div className="task-detail__section-heading">
            <h2>
              <TeamOutlined />
              Người thực hiện
            </h2>
            <span>
              {verified}/{assignees.length} đã xác minh
            </span>
          </div>
          <p className="task-detail__hint">
            Tiến độ tổng hợp là trung bình tiến độ đã cập nhật của các phân
            công; 100% tiến độ chưa đồng nghĩa đã xác minh.
          </p>
          {assignees.length ? (
            <div className="task-detail__assignees">
              {assignees.map((item) => {
                const value = progressValue(item.progress_percent);
                const canVerify =
                  canScore &&
                  onScoreAssignment &&
                  assignableUserIds.has(item.user_id) &&
                  item.status === "SUBMITTED";
                return (
                  <article className="task-detail__assignee" key={item.user_id}>
                    <div className="task-detail__assignee-heading">
                      <Avatar size={36} icon={<UserOutlined />} />
                      <div>
                        <strong>
                          {item.full_name || "Chưa có tên"}
                          {String(item.user_id) === String(currentUserId) && (
                            <small> (Bạn)</small>
                          )}
                        </strong>
                        <span>Phân công #{item.assignment_id ?? "—"}</span>
                      </div>
                      <StatusTag status={item.status} />
                    </div>
                    <div className="task-detail__assignee-progress">
                      <span>Tiến độ thực hiện</span>
                      <strong>
                        {value == null ? "Chưa cập nhật" : `${value}%`}
                      </strong>
                    </div>
                    {value != null && (
                      <Progress
                        percent={value}
                        showInfo={false}
                        size="small"
                        strokeColor="#2563eb"
                      />
                    )}
                    <dl className="task-detail__fields">
                      <DetailField label="Sản phẩm đầu ra đã nộp">
                        {item.submitted_output_count == null
                          ? "Chưa cập nhật"
                          : `${item.submitted_output_count} · ${item.verified_output_count ?? 0} đã xác minh`}
                      </DetailField>
                      <DetailField label="Kết quả chất lượng">
                        <span
                          className={
                            item.quality_status === "FAIL"
                              ? "task-detail__warning"
                              : ""
                          }
                        >
                          {item.status !== "VERIFIED"
                            ? "Chưa đánh giá"
                            : item.quality_status === "PASS"
                              ? "Đạt yêu cầu"
                              : item.quality_status === "FAIL"
                                ? "Không đạt yêu cầu"
                                : "Chưa cập nhật"}
                        </span>
                      </DetailField>
                      {item.submitted_at && (
                        <DetailField label="Thời điểm nộp">
                          {taskDateTime(item.submitted_at)}
                        </DetailField>
                      )}
                      {item.result_verified_at && (
                        <DetailField label="Thời điểm xác minh">
                          {taskDateTime(item.result_verified_at)}
                        </DetailField>
                      )}
                      {item.final_score != null && (
                        <DetailField label="Điểm kết quả">
                          {Number(item.final_score).toLocaleString("vi-VN", {
                            maximumFractionDigits: 1,
                          })}
                        </DetailField>
                      )}
                      {item.status === "VERIFIED" && (
                        <DetailField label="Vi phạm ghi nhận">
                          {item.major_error_count ?? 0} lỗi nghiêm trọng ·{" "}
                          {item.late_count ?? 0} lần trễ
                        </DetailField>
                      )}
                    </dl>
                    {item.result_verification_note && (
                      <p className="task-detail__verification-note">
                        <SafetyCertificateOutlined />
                        {item.result_verification_note}
                      </p>
                    )}
                    {canVerify && (
                      <div className="task-detail__verify">
                        <Button
                          icon={<SafetyCertificateOutlined />}
                          disabled={!(item.verified_output_count > 0)}
                          onClick={() => {
                            onScoreAssignment(
                              task.id,
                              item.user_id,
                              item.full_name,
                            );
                            onClose();
                          }}
                        >
                          Đánh giá kết quả
                        </Button>
                        {!(item.verified_output_count > 0) && (
                          <span>
                            Cần xác minh minh chứng trước khi đánh giá kết quả.
                          </span>
                        )}
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          ) : (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description="Chưa có người thực hiện"
            />
          )}
        </section>
      </div>
    </Drawer>
  );
}
