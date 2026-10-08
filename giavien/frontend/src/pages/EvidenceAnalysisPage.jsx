import {
  Breadcrumb,
  Button,
  Card,
  Descriptions,
  Progress,
  Space,
  Typography,
  List,
  Tag,
  Row,
  Col,
  Badge,
} from "antd";
import {
  ReloadOutlined,
  CheckCircleFilled,
  CloseCircleFilled,
  HomeOutlined,
} from "@ant-design/icons";
import { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { evidenceApi } from "../api/evidenceApi";
import { apiClient } from "../api/client";
import { normalizePercentScore } from "../utils/formatters";

const { Title, Text, Paragraph } = Typography;

/** Kết xuất thành phần giao diện và xử lý dữ liệu liên quan. */
export default function EvidenceAnalysisPage() {
  const { evidenceId } = useParams();
  const [analysis, setAnalysis] = useState(null);
  const [task, setTask] = useState(null);
  const [analyzing, setAnalyzing] = useState(false);

  /** Nạp dữ liệu cần thiết cho màn hình hiện tại. */
  const load = () =>
    evidenceApi.analysis(evidenceId).then((data) => {
      setAnalysis(data);
      if (data?.task_id) {
        apiClient
          .get(`/tasks/${data.task_id}`)
          .then((r) => setTask(r.data))
          .catch(() => {});
      }
    });
  useEffect(() => {
    load();
  }, [evidenceId]);

  /** Phân tích dữ liệu được chọn và hiển thị kết quả. */
  const analyze = async () => {
    setAnalyzing(true);
    try {
      await evidenceApi.analyze(evidenceId);
      await load();
    } finally {
      setAnalyzing(false);
    }
  };

  if (!analysis) return null;

  const score = normalizePercentScore(analysis.relevance_score);
  /** Ánh xạ điểm phân tích sang màu hiển thị. */
  const getScoreColor = (s) => {
    if (s >= 85) return "#10b981";
    if (s >= 65) return "#f59e0b";
    return "#ef4444";
  };
  /** Ánh xạ điểm phân tích sang nhãn tiếng Việt. */
  const getScoreLabel = (s) => {
    if (s >= 90) return "Xuất sắc";
    if (s >= 80) return "Tốt";
    if (s >= 65) return "Đạt yêu cầu";
    if (s >= 40) return "Chưa đạt";
    return "Không phù hợp";
  };

  const scoreColor = getScoreColor(score);

  return (
    <div className="page evidence-analysis-page">
      <div className="evidence-analysis-header">
        <Breadcrumb
          items={[
            {
              title: (
                <Link to="/evidences">
                  <HomeOutlined /> Minh chứng
                </Link>
              ),
            },
            { title: "Phân tích minh chứng" },
          ]}
        />
        <div className="page-title-row evidence-analysis-title-row">
          <div>
            <Title level={3}>Phân tích minh chứng</Title>
            <Text type="secondary">
              Đối chiếu nội dung sản phẩm với nhiệm vụ và tiêu chí kiểm tra
            </Text>
          </div>
          <Button
            icon={<ReloadOutlined />}
            onClick={analyze}
            type="primary"
            loading={analyzing}
          >
            {analyzing ? "Đang phân tích..." : "Phân tích lại"}
          </Button>
        </div>
      </div>

      <Row gutter={[18, 18]} className="evidence-analysis-grid">
        {/* LEFT PANEL: Input (Extracted Text) */}
        <Col xs={24} lg={8}>
          <Card
            title="Nội dung trích xuất"
            className="evidence-analysis-card evidence-analysis-input-card"
          >
            <pre className="text-preview">
              {analysis.extracted_text || "Chưa có nội dung"}
            </pre>
          </Card>
        </Col>

        {/* RIGHT PANEL: Output (AI Results) */}
        <Col xs={24} lg={16}>
          <Space
            direction="vertical"
            size="middle"
            className="evidence-analysis-results"
          >
            {/* Card thông tin nhiệm vụ */}
            {(task || analysis?.task_id) && (
              <Card
                size="small"
                className="evidence-analysis-card evidence-task-card"
                title={
                  <span
                    style={{ fontSize: 14, fontWeight: 700, color: "#1e293b" }}
                  >
                    Nhiệm vụ liên quan
                  </span>
                }
                style={{ background: "#f8fafc", borderColor: "#e2e8f0" }}
              >
                {task ? (
                  <Descriptions size="small" column={{ xs: 1, sm: 2 }}>
                    <Descriptions.Item label="Tên" span={2}>
                      <span style={{ fontWeight: 600 }}>{task.title}</span>
                    </Descriptions.Item>
                    <Descriptions.Item label="Trạng thái">
                      <Tag
                        color={task.status === "VERIFIED" ? "green" : "default"}
                      >
                        {task.status === "VERIFIED"
                          ? "Đã xác minh"
                          : task.status}
                      </Tag>
                    </Descriptions.Item>
                    <Descriptions.Item label="Mã công việc">
                      {task.work_catalog_code || "—"}
                    </Descriptions.Item>
                    <Descriptions.Item label="Hạn xử lý">
                      {task.deadline
                        ? new Date(task.deadline).toLocaleDateString("vi-VN")
                        : "—"}
                    </Descriptions.Item>
                    <Descriptions.Item label="Hệ số quy đổi">
                      {task.conversion_factor ?? "—"}
                    </Descriptions.Item>
                    {task.description && (
                      <Descriptions.Item label="Mô tả" span={2}>
                        <span style={{ color: "#64748b", fontSize: 13 }}>
                          {task.description}
                        </span>
                      </Descriptions.Item>
                    )}
                    {task.assignees?.length > 0 && (
                      <Descriptions.Item label="Người thực hiện" span={2}>
                        <span>
                          {task.assignees.map((a) => a.full_name).join(", ")}
                        </span>
                      </Descriptions.Item>
                    )}
                  </Descriptions>
                ) : (
                  <span style={{ color: "#94a3b8", fontSize: 13 }}>
                    Đang tải thông tin nhiệm vụ #{analysis.task_id}...
                  </span>
                )}
              </Card>
            )}

            <Card className="evidence-analysis-card evidence-score-card">
              <Row gutter={[24, 20]} align="middle" wrap>
                <Col>
                  <div className="evidence-score-summary">
                    <Progress
                      type="circle"
                      percent={score}
                      strokeColor={scoreColor}
                      format={(percent) => (
                        <div
                          style={{
                            display: "flex",
                            flexDirection: "column",
                            lineHeight: 1,
                          }}
                        >
                          <span
                            style={{
                              fontSize: 28,
                              fontWeight: 800,
                              color: scoreColor,
                            }}
                          >
                            {percent}
                          </span>
                          <span style={{ fontSize: 16, color: "#888" }}>
                            / 100
                          </span>
                        </div>
                      )}
                      size={116}
                    />
                    <div className="evidence-score-label">
                      <Tag
                        color={scoreColor}
                        style={{
                          fontWeight: 600,
                          border: "none",
                          borderRadius: 12,
                        }}
                      >
                        {getScoreLabel(score)}
                      </Tag>
                    </div>
                  </div>
                </Col>
                <Col flex="auto">
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 10,
                      marginBottom: 12,
                    }}
                  >
                    <Title level={4} style={{ margin: 0 }}>
                      Kết quả đánh giá
                    </Title>
                    <Badge
                      status={
                        analysis.status === "ANALYZED"
                          ? "success"
                          : "processing"
                      }
                      text={
                        analysis.status === "ANALYZED"
                          ? "Đã phân tích"
                          : analysis.status
                      }
                    />
                  </div>

                  <div
                    style={{
                      background: "#f8fafc",
                      padding: 16,
                      borderRadius: 8,
                      border: "1px solid #e2e8f0",
                    }}
                  >
                    <div
                      style={{
                        color: "#334155",
                        fontSize: 13,
                        fontWeight: 700,
                        letterSpacing: "0.02em",
                        marginBottom: 6,
                      }}
                    >
                      Nhận xét
                    </div>
                    <Paragraph
                      style={{ margin: 0, color: "#475569", fontSize: 15 }}
                    >
                      {analysis.summary || "Không có nhận xét"}
                    </Paragraph>
                  </div>
                </Col>
              </Row>
            </Card>

            {/* Checklist and Strengths/Weaknesses Row */}
            <Row gutter={[16, 16]} className="evidence-analysis-bottom-row">
              <Col xs={24} md={12}>
                <Card
                  title="Checklist kiểm tra"
                  className="evidence-analysis-card evidence-checklist-card"
                >
                  <List
                    size="small"
                    dataSource={analysis.checklist || []}
                    renderItem={(item) => (
                      <List.Item
                        style={{
                          padding: "8px 12px",
                          background: "rgba(0,0,0,0.02)",
                          borderRadius: 8,
                          marginBottom: 8,
                          border: "none",
                        }}
                      >
                        <Space align="start" style={{ width: "100%" }}>
                          {item.met ? (
                            <CheckCircleFilled
                              style={{ color: "#10b981", marginTop: 4 }}
                            />
                          ) : (
                            <CloseCircleFilled
                              style={{ color: "#ef4444", marginTop: 4 }}
                            />
                          )}
                          <div style={{ flex: 1 }}>
                            <Text strong={!item.met} style={{ fontSize: 16 }}>
                              {item.item}
                            </Text>
                            {item.note && (
                              <div
                                style={{
                                  color: "#64748b",
                                  fontSize: 16,
                                  marginTop: 4,
                                }}
                              >
                                {item.note}{" "}
                                {!item.met && (
                                  <Text type="danger">
                                    (Trừ {item.deduction}đ)
                                  </Text>
                                )}
                              </div>
                            )}
                          </div>
                        </Space>
                      </List.Item>
                    )}
                    locale={{ emptyText: "Không có tiêu chí kiểm tra" }}
                  />
                </Card>
              </Col>

              <Col xs={24} md={12}>
                <Card
                  title="Điểm mạnh & Cần cải thiện"
                  className="evidence-analysis-card evidence-strength-card"
                >
                  <div style={{ marginBottom: 16 }}>
                    <Text
                      strong
                      style={{
                        color: "#10b981",
                        textTransform: "uppercase",
                        fontSize: 16,
                      }}
                    >
                      Điểm mạnh
                    </Text>
                    <List
                      size="small"
                      dataSource={analysis.strengths || []}
                      renderItem={(item) => (
                        <List.Item
                          style={{
                            border: "none",
                            padding: "4px 0",
                            color: "#475569",
                            fontSize: 16,
                          }}
                        >
                          <span style={{ color: "#10b981", marginRight: 8 }}>
                            ●
                          </span>{" "}
                          {item}
                        </List.Item>
                      )}
                      locale={{ emptyText: "Không có điểm mạnh nổi bật" }}
                    />
                  </div>
                  <div
                    style={{ borderTop: "1px solid #f0f0f0", margin: "12px 0" }}
                  />
                  <div>
                    <Text
                      strong
                      style={{
                        color: "#f59e0b",
                        textTransform: "uppercase",
                        fontSize: 16,
                      }}
                    >
                      Cần cải thiện
                    </Text>
                    <List
                      size="small"
                      dataSource={analysis.weaknesses || []}
                      renderItem={(item) => (
                        <List.Item
                          style={{
                            border: "none",
                            padding: "4px 0",
                            color: "#475569",
                            fontSize: 16,
                          }}
                        >
                          <span style={{ color: "#f59e0b", marginRight: 8 }}>
                            ●
                          </span>{" "}
                          {item}
                        </List.Item>
                      )}
                      locale={{ emptyText: "Không có điểm cần cải thiện" }}
                    />
                  </div>
                </Card>
              </Col>
            </Row>
          </Space>
        </Col>
      </Row>
    </div>
  );
}
