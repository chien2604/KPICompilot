import {
  Alert,
  Avatar,
  Button,
  Card,
  Col,
  Empty,
  Form,
  InputNumber,
  Progress,
  Row,
  Select,
  Skeleton,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import {
  BulbOutlined,
  CheckCircleOutlined,
  ReloadOutlined,
  SaveOutlined,
  UserOutlined,
} from "@ant-design/icons";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { authApi } from "../api/authApi";
import { kpiApi } from "../api/kpiApi";
import { useAuth } from "../contexts/AuthContext";
import { kpiTemplateLabel, riskLevelLabel } from "../utils/formatters";
import "../styles/review-workspace.css";
import { useEvaluationData } from "../contexts/EvaluationDataContext";
import { currentEvaluationMonth } from "../utils/evaluationData";

const MANAGEMENT_FIELDS = [
  ["implementation_level", "Năng lực tổ chức thực hiện"],
  ["cohesion_level", "Đoàn kết nội bộ"],
];
const NGUYEN_HUU_TUNG_KPI_TEMPLATE = "NGUYEN_HUU_TUNG_TRUONG_PHONG_KINH_TE";

/** Kết xuất thành phần giao diện và xử lý dữ liệu liên quan. */
export default function KpiEvaluationPage() {
  const { userId } = useParams();
  const month = currentEvaluationMonth();
  return (
    <KpiEvaluation key={`${userId}:${month}`} userId={userId} month={month} />
  );
}

function KpiEvaluation({ userId, month }) {
  const navigate = useNavigate();
  const evaluationData = useEvaluationData();
  const initialData = evaluationData.get(userId, month);
  const { user: currentUser } = useAuth();
  const [form] = Form.useForm();
  const [profile, setProfile] = useState(
    initialData ? { user: initialData.user } : null,
  );
  const [score, setScore] = useState(initialData?.score ?? null);
  const [criteria, setCriteria] = useState(initialData?.criteria ?? []);
  const [inputs, setInputs] = useState(initialData?.inputs ?? {});
  const [selectableUsers, setSelectableUsers] = useState([]);
  const [loading, setLoading] = useState(!initialData);
  const [refreshing, setRefreshing] = useState(true);
  const [peopleLoading, setPeopleLoading] = useState(false);
  const peopleRequest = useRef(null);
  const [saving, setSaving] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [dirty, setDirty] = useState(false);
  const request = useRef(0);

  const isSelf =
    String(currentUser?.user_id ?? currentUser?.id) === String(userId);
  const canReview =
    !currentUser?.is_admin &&
    String(profile?.user?.manager_id) ===
      String(currentUser?.user_id ?? currentUser?.id);

  /** Nạp dữ liệu cần thiết cho màn hình hiện tại. */
  const load = async ({ reuseRecent = false } = {}) => {
    const version = ++request.current;
    setLoading(!evaluationData.get(userId, month));
    setRefreshing(true);
    setLoadError("");
    try {
      const data = await evaluationData.refresh(userId, month, { reuseRecent });
      if (version !== request.current) return;
      setProfile({ user: data.user });
      setCriteria(data.criteria);
      setScore(data.score);
      setInputs(data.inputs);
      form.resetFields();
      form.setFieldsValue({
        common_scores: isSelf
          ? data.inputs.self_scores
          : data.inputs.reviewed_scores,
        management_review: data.inputs.management_review,
      });
      setDirty(false);
    } catch (error) {
      if (version !== request.current) return;
      if (!evaluationData.get(userId, month)) setProfile(null);
      setLoadError(error.response?.data?.detail || "Không thể tải hồ sơ KPI.");
    } finally {
      if (version === request.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  };

  const loadPeople = () => {
    if (peopleRequest.current || selectableUsers.length) return;
    setPeopleLoading(true);
    peopleRequest.current = authApi
      .assignableUsers()
      .then(setSelectableUsers)
      .catch(() =>
        message.error("Không tải được danh sách cán bộ. Vui lòng thử lại."),
      )
      .finally(() => {
        setPeopleLoading(false);
        peopleRequest.current = null;
      });
  };

  useEffect(() => {
    load({ reuseRecent: true });
    return () => {
      request.current += 1;
    };
  }, [userId, month, evaluationData]);

  const groupedUsers = useMemo(() => {
    const users = [
      ...(profile?.user ? [profile.user] : []),
      ...selectableUsers,
    ];
    const uniqueUsers = [
      ...new Map(users.map((person) => [person.id, person])).values(),
    ];
    const groups = {};
    uniqueUsers.forEach((person) => {
      const department = person.department_name || person.department || "Khác";
      if (!groups[department]) groups[department] = [];
      groups[department].push({
        value: person.id,
        label: `${person.full_name} · ${person.position_title || "Chưa cập nhật"}`,
      });
    });
    return Object.entries(groups).map(([label, options]) => ({
      label,
      options,
    }));
  }, [currentUser, profile, selectableUsers]);

  /** Kiểm tra và lưu dữ liệu do người dùng nhập. */
  const saveAndRecompute = async () => {
    try {
      const values = await form.validateFields();
      setSaving(true);
      evaluationData.invalidate(userId, month);
      if (isSelf) {
        const savedInputs = await kpiApi.saveSelfAssessment(
          userId,
          {
            common_scores: values.common_scores || {},
          },
          month,
        );
        setInputs(savedInputs);
        evaluationData.remember(userId, month, {
          user: profile.user,
          criteria,
          score,
          inputs: savedInputs,
          period_month: month,
        });
        message.success("Đã lưu tự đánh giá tháng.");
      } else {
        const savedInputs = await kpiApi.reviewAssessment(
          userId,
          {
            common_scores: values.common_scores || {},
            implementation_level:
              values.management_review?.implementation_level,
            cohesion_level: values.management_review?.cohesion_level,
          },
          month,
        );
        setInputs(savedInputs);
        setScore(null);
        const result = await kpiApi.recompute(userId, month);
        setScore(result);
        evaluationData.remember(userId, month, {
          user: profile.user,
          criteria,
          score: result,
          inputs: savedInputs,
          period_month: month,
        });
        message.success("Đã duyệt đầu vào và tính điểm theo dõi tháng.");
      }
      setDirty(false);
    } catch (error) {
      if (!error.errorFields)
        message.error(
          error.response?.data?.detail ||
            "Không thể lưu đánh giá hoặc tính lại KPI.",
        );
    } finally {
      setSaving(false);
    }
  };

  /** Xác nhận kết quả sau khi kiểm tra đầy đủ điều kiện. */
  const confirmTrackingScore = async () => {
    setConfirming(true);
    try {
      const result = await kpiApi.confirmScore(userId, month);
      setScore(result);
      evaluationData.remember(userId, month, {
        user: profile.user,
        criteria,
        score: result,
        inputs,
        period_month: month,
      });
      message.success("Đã xác nhận điểm theo dõi của kỳ hiện tại.");
    } catch (error) {
      message.error(
        error.response?.data?.detail || "Không thể xác nhận điểm KPI.",
      );
    } finally {
      setConfirming(false);
    }
  };

  if (loading)
    return (
      <div className="page review-workspace">
        <section className="review-panel">
          <Skeleton active paragraph={{ rows: 10 }} />
        </section>
      </div>
    );
  if (!profile)
    return (
      <div className="page review-workspace">
        <Alert
          type="error"
          showIcon
          message="Chưa tải được hồ sơ KPI"
          description={loadError}
          action={<Button onClick={load}>Thử lại</Button>}
        />
      </div>
    );

  const target = profile.user;
  const isIndividualTemplate =
    target.kpi_role_template === NGUYEN_HUU_TUNG_KPI_TEMPLATE;
  const isManager = ["UNIT_HEAD", "UNIT_DEPUTY"].includes(
    target.organization_role,
  );
  const missingInputs = score?.breakdown_json?.missing_inputs || [];
  const breakdown = score?.breakdown_json?.breakdown || [];
  const missingInputLabel = (item) => {
    if (typeof item !== "string")
      return (
        item?.message || item?.label || item?.name || "Cần bổ sung dữ liệu"
      );
    const labels = {
      TASK_ASSIGNMENTS: "Chưa có nhiệm vụ trong kỳ",
      d: "Kết quả nhân sự thuộc phạm vi quản lý",
      implementation_level: "Năng lực tổ chức thực hiện",
      cohesion_level: "Đoàn kết nội bộ",
    };
    if (labels[item]) return labels[item];
    const [prefix, code] = item.includes(":")
      ? item.split(":")
      : ["DUYET", item];
    const criterion = criteria.find((row) => row.criterion_code === code);
    return `${["SELF", "TU_DANH_GIA"].includes(prefix) ? "Tự đánh giá" : "Duyệt đánh giá"}: ${criterion?.criterion_name || code}`;
  };

  return (
    <div className="page review-workspace kpi-evaluation">
      <header className="review-page-header">
        <div>
          <span className="review-eyebrow">
            KỲ ĐÁNH GIÁ ·{" "}
            {new Date(`${month}-01T00:00:00`).toLocaleDateString("vi-VN", {
              month: "2-digit",
              year: "numeric",
            })}
          </span>
          <h1>Đánh giá KPI</h1>
          <p>
            {isIndividualTemplate
              ? "Mẫu riêng của Nguyễn Hữu Tùng · Trưởng phòng Kinh tế"
              : "Theo dõi kết quả tháng theo Nghị định 335 · UBND phường Gia Viên"}
          </p>
        </div>
        <div className="kpi-evaluation__person-select">
          <label>Cán bộ được đánh giá</label>
          <Select
            disabled={saving || confirming}
            aria-label="Cán bộ được đánh giá"
            loading={peopleLoading}
            onDropdownVisibleChange={(open) => {
              if (open) loadPeople();
            }}
            showSearch
            optionFilterProp="label"
            options={groupedUsers}
            value={Number(userId)}
            onChange={(value) => navigate(`/kpi/${value}`)}
            style={{ width: "100%" }}
          />
        </div>
      </header>
      {refreshing && (
        <div className="review-muted" role="status">
          Đang cập nhật dữ liệu đánh giá…
        </div>
      )}
      {loadError && (
        <Alert
          type="warning"
          showIcon
          message="Chưa cập nhật được dữ liệu mới"
          description={loadError}
          action={<Button onClick={() => load()}>Thử lại</Button>}
        />
      )}

      {!target.is_kpi_eligible && (
        <Alert
          type="info"
          showIcon
          message="Chưa thuộc phạm vi KPI hiện hành"
          description="Hồ sơ chưa có mẫu KPI được phê duyệt."
        />
      )}

      {target.is_kpi_eligible && (
        <>
          <Row gutter={[16, 16]} className="kpi-evaluation__overview">
            <Col xs={24} lg={8}>
              <Card className="kpi-person-card">
                <div className="kpi-person-card__identity">
                  <Avatar
                    size={62}
                    src={target.avatar_url}
                    icon={<UserOutlined />}
                  />
                  <div>
                    <strong>{target.full_name}</strong>
                    <span>{target.position_title}</span>
                    <small>{target.department}</small>
                  </div>
                </div>
                <Tag color="blue">
                  {kpiTemplateLabel[target.kpi_role_template] ||
                    "Mẫu KPI hiện hành"}
                </Tag>
                <p className="review-muted">
                  {isSelf
                    ? "Bạn đang tự đánh giá kết quả công tác."
                    : canReview
                      ? "Bạn có thẩm quyền duyệt đánh giá hồ sơ này."
                      : "Bạn đang xem kết quả đánh giá."}
                </p>
              </Card>
            </Col>
            <Col xs={24} lg={16}>
              <Card title="Kết quả hiện tại" className="kpi-result-card">
                {score ? (
                  <Row gutter={20} align="middle">
                    <Col flex="118px">
                      <Progress
                        type="dashboard"
                        size={104}
                        percent={score.total_score}
                        strokeColor={
                          score.risk_level === "HIGH" ? "#dc2626" : "#2563eb"
                        }
                        format={(value) => `${value}/100`}
                      />
                    </Col>
                    <Col flex="auto">
                      <Typography.Title level={4}>
                        {score.reference_level || score.classification}
                      </Typography.Title>
                      <Tag
                        color={
                          score.risk_level === "HIGH"
                            ? "red"
                            : score.risk_level === "MEDIUM"
                              ? "gold"
                              : "blue"
                        }
                      >
                        Rủi ro{" "}
                        {riskLevelLabel[score.risk_level] || score.risk_level}
                      </Tag>
                      <Tag
                        color={
                          score.score_status === "CONFIRMED" ? "green" : "gold"
                        }
                      >
                        {score.score_status === "CONFIRMED"
                          ? "Đã xác nhận"
                          : "Chờ xác nhận"}
                      </Tag>
                      {missingInputs.length > 0 && (
                        <Alert
                          style={{ marginTop: 12 }}
                          type="warning"
                          showIcon
                          message={`Kết quả tạm tính, còn ${missingInputs.length} đầu vào thiếu`}
                        />
                      )}
                    </Col>
                  </Row>
                ) : (
                  <Empty description="Chưa tính điểm cho kỳ hiện tại" />
                )}
              </Card>
            </Col>
          </Row>

          {(isSelf || canReview) && (
            <Form
              form={form}
              initialValues={{
                common_scores: isSelf
                  ? inputs.self_scores
                  : inputs.reviewed_scores,
                management_review: inputs.management_review,
              }}
              layout="vertical"
              onValuesChange={() => setDirty(true)}
              disabled={saving || confirming || refreshing || !!loadError}
            >
              <Row gutter={[16, 16]} align="top">
                <Col xs={24} xl={18}>
                  <Card
                    title={
                      isIndividualTemplate
                        ? "Mẫu KPI riêng · 30 điểm chung + 70 điểm kết quả"
                        : "Phần A · Tiêu chí chung (30 điểm)"
                    }
                    extra={
                      isSelf
                        ? "Cán bộ tự đánh giá"
                        : "Người có thẩm quyền duyệt"
                    }
                    className="kpi-criteria-card"
                  >
                    <div className="kpi-criteria-grid">
                      {criteria.map((criterion, index) => (
                        <div
                          className="kpi-criterion-row"
                          key={criterion.criterion_code}
                        >
                          <span className="kpi-criterion-row__number">
                            {index + 1}
                          </span>
                          <span className="kpi-criterion-row__content">
                            <strong>{criterion.criterion_code}</strong>
                            <span>{criterion.criterion_name}</span>
                          </span>
                          <Form.Item
                            name={["common_scores", criterion.criterion_code]}
                            rules={[
                              { required: true, message: "Chưa nhập điểm" },
                            ]}
                          >
                            <InputNumber
                              min={0}
                              max={criterion.max_score}
                              step={0.5}
                              addonAfter={`/ ${criterion.max_score}`}
                            />
                          </Form.Item>
                        </div>
                      ))}
                    </div>
                  </Card>

                  {isManager && canReview && !isIndividualTemplate && (
                    <Card
                      title="Chỉ số bổ sung cho lãnh đạo, quản lý"
                      className="kpi-management-card"
                      style={{ marginTop: 16 }}
                    >
                      <Row gutter={16}>
                        <Col xs={24} md={8}>
                          <Form.Item label="Kết quả nhân sự trực thuộc">
                            <InputNumber
                              disabled
                              value={(() => {
                                const ratio = breakdown
                                  .flatMap((group) => group.metrics || [])
                                  .find((item) => item.code === "d")?.ratio;
                                return ratio == null ? null : ratio * 100;
                              })()}
                              placeholder="Chưa có dữ liệu"
                              addonAfter="%"
                            />
                          </Form.Item>
                        </Col>
                        {MANAGEMENT_FIELDS.map(([code, label]) => (
                          <Col xs={24} md={8} key={code}>
                            <Form.Item
                              name={["management_review", code]}
                              label={label}
                              rules={[
                                { required: true, message: "Chưa chọn mức" },
                              ]}
                            >
                              <Select
                                options={[
                                  {
                                    value: "FULL",
                                    label: "Đáp ứng đầy đủ (100%)",
                                  },
                                  {
                                    value: "PARTIAL",
                                    label: "Đáp ứng một phần (50%)",
                                  },
                                ]}
                              />
                            </Form.Item>
                          </Col>
                        ))}
                      </Row>
                    </Card>
                  )}
                </Col>
                <Col xs={24} xl={6}>
                  <Card className="kpi-assistant-card">
                    <div className="kpi-assistant-card__robot">
                      <BulbOutlined />
                    </div>
                    <Typography.Title level={5}>
                      Kiểm tra trước khi lưu
                    </Typography.Title>
                    {missingInputs.length ? (
                      <Alert
                        type="warning"
                        showIcon
                        message={`${missingInputs.length} đầu vào đang thiếu`}
                        description="Bổ sung dữ liệu trước khi xác nhận kết quả."
                      />
                    ) : score?.breakdown_json?.is_complete === true ? (
                      <div className="kpi-assistant-card__complete">
                        <CheckCircleOutlined />
                        <span>Các đầu vào hiện đã đầy đủ.</span>
                      </div>
                    ) : (
                      <p className="review-muted">
                        {score
                          ? "Kết quả chưa đủ điều kiện xác nhận."
                          : "Chưa có kết quả tính điểm để kiểm tra đầu vào."}
                      </p>
                    )}
                    {missingInputs.length > 0 && (
                      <ul className="review-observations">
                        {missingInputs.map((item, index) => (
                          <li key={index}>{missingInputLabel(item)}</li>
                        ))}
                      </ul>
                    )}
                    <div className="kpi-assistant-card__tips">
                      <strong>
                        <BulbOutlined /> Lưu ý đánh giá
                      </strong>
                      <span>
                        Đối chiếu kết quả nhiệm vụ và minh chứng kèm theo.
                      </span>
                      <span>
                        Gợi ý chỉ để tham khảo, không tự sửa điểm đã nhập.
                      </span>
                      <span>
                        {isSelf
                          ? "Lưu tự đánh giá để người quản lý duyệt và tính điểm."
                          : "Lưu và tính lại điểm trước khi xác nhận kết quả tháng."}
                      </span>
                    </div>
                  </Card>
                </Col>
              </Row>

              <div className="kpi-sticky-actions">
                <span className="kpi-evaluation__save-state">
                  {dirty ? "Có thay đổi chưa lưu" : "Đánh giá tháng hiện tại"}
                </span>
                <Button
                  icon={<ReloadOutlined />}
                  onClick={load}
                  disabled={saving || confirming}
                >
                  Tải lại
                </Button>
                <Button
                  type="primary"
                  icon={<SaveOutlined />}
                  loading={saving}
                  disabled={refreshing || !!loadError || confirming}
                  onClick={saveAndRecompute}
                >
                  {isSelf ? "Lưu tự đánh giá" : "Lưu và tính điểm"}
                </Button>
                {canReview && score && score.score_status !== "CONFIRMED" && (
                  <Button
                    icon={<CheckCircleOutlined />}
                    loading={confirming}
                    disabled={
                      dirty ||
                      refreshing ||
                      !!loadError ||
                      saving ||
                      missingInputs.length > 0 ||
                      score.breakdown_json?.is_complete !== true
                    }
                    onClick={confirmTrackingScore}
                  >
                    Xác nhận điểm
                  </Button>
                )}
              </div>
            </Form>
          )}

          <Card
            title="Cơ cấu điểm và căn cứ đánh giá"
            className="kpi-evaluation__breakdown"
          >
            <Table
              rowKey="group_code"
              pagination={false}
              dataSource={breakdown}
              scroll={{ x: 620 }}
              locale={{
                emptyText: "Chưa có kết quả tính điểm cho tháng hiện tại",
              }}
              columns={[
                { title: "Nhóm", dataIndex: "group_name" },
                { title: "Điểm tối đa", dataIndex: "max_score", width: 130 },
                { title: "Điểm", dataIndex: "score", width: 110 },
                {
                  title: "Căn cứ",
                  dataIndex: "reasons",
                  render: (reasons = []) => reasons.join(" "),
                },
              ]}
            />
          </Card>
        </>
      )}
    </div>
  );
}
