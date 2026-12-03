import {
  Alert,
  Breadcrumb,
  Button,
  Empty,
  Progress,
  Skeleton,
  Tabs,
  Tag,
  message,
} from "antd";
import {
  ArrowLeftOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  FileTextOutlined,
  LinkOutlined,
  ReloadOutlined,
} from "@ant-design/icons";
import { useEffect, useRef, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { evidenceApi } from "../api/evidenceApi";
import { apiClient } from "../api/client";
import StatusTag from "../components/StatusTag";
import EvidenceSourceButton from "../components/EvidenceSourceButton";
import { formatDate, normalizePercentScore } from "../utils/formatters";
import { getEvidenceSourceUrl } from "../utils/evidenceSources";
import "../styles/review-workspace.css";

export default function EvidenceAnalysisPage() {
  const { evidenceId } = useParams();
  const [analysis, setAnalysis] = useState(null);
  const [task, setTask] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [taskError, setTaskError] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const request = useRef(0);

  const load = async () => {
    const version = ++request.current;
    setLoading(true);
    setError("");
    setTask(null);
    setTaskError(false);
    try {
      const data = await evidenceApi.analysis(evidenceId);
      if (version !== request.current) return;
      setAnalysis(data);
      if (data.task_id) {
        try {
          const response = await apiClient.get(`/tasks/${data.task_id}`);
          if (version === request.current) setTask(response.data);
        } catch {
          if (version === request.current) setTaskError(true);
        }
      }
    } catch (err) {
      if (version === request.current) {
        setAnalysis(null);
        setError(
          err.response?.data?.detail ||
            "Không thể tải kết quả phân tích minh chứng.",
        );
      }
    } finally {
      if (version === request.current) setLoading(false);
    }
  };

  useEffect(() => {
    load();
    return () => {
      request.current += 1;
    };
  }, [evidenceId]);

  const analyze = async () => {
    setAnalyzing(true);
    try {
      await evidenceApi.analyze(evidenceId);
      await load();
    } catch (err) {
      message.error(
        err.response?.data?.detail ||
          "Không thể phân tích minh chứng. Vui lòng thử lại.",
      );
    } finally {
      setAnalyzing(false);
    }
  };

  const externalLink = analysis?.source_type === "EXTERNAL_LINK";
  const sourceUrl = getEvidenceSourceUrl(analysis);
  const linkWithoutText = externalLink && !analysis?.extracted_text;
  const hasScore =
    !linkWithoutText &&
    analysis?.relevance_score != null &&
    analysis.relevance_score !== "" &&
    Number.isFinite(Number(analysis.relevance_score));
  const score = hasScore
    ? normalizePercentScore(analysis.relevance_score)
    : null;
  const checklist = !linkWithoutText && Array.isArray(analysis?.checklist)
    ? analysis.checklist
    : [];
  const metCount = checklist.filter((item) => item.met === true).length;
  const scoreColor = score >= 65 ? "#2563eb" : "#dc2626";
  const observations = (items, emptyText) =>
    items?.length ? (
      <ul className="review-observations">
        {items.map((item, index) => (
          <li key={index}>{item}</li>
        ))}
      </ul>
    ) : (
      <p className="review-muted">{emptyText}</p>
    );

  return (
    <div className="page review-workspace analysis-review">
      <Breadcrumb
        items={[
          { title: <Link to="/evidences">Minh chứng</Link> },
          { title: "Phân tích minh chứng" },
        ]}
      />
      <header className="review-page-header">
        <div>
          <span className="review-eyebrow">ĐỐI CHIẾU SẢN PHẨM</span>
          <h1>Phân tích minh chứng</h1>
          <p>Kiểm tra mức độ phù hợp, tiêu chí và nội dung cần bổ sung.</p>
        </div>
        <div className="review-header-actions">
          <EvidenceSourceButton evidence={analysis} original />
          <Link to="/evidences">
            <Button icon={<ArrowLeftOutlined />}>Minh chứng</Button>
          </Link>
          <Button
            type="primary"
            icon={<ReloadOutlined />}
            loading={analyzing}
            disabled={loading || !analysis || analysis.status === "PROCESSING" || linkWithoutText}
            onClick={analyze}
          >
            Phân tích lại
          </Button>
        </div>
      </header>
      {loading ? (
        <section className="review-panel">
          <Skeleton active paragraph={{ rows: 7 }} />
        </section>
      ) : error ? (
        <Alert
          type="error"
          showIcon
          message="Chưa tải được minh chứng"
          description={error}
          action={<Button onClick={load}>Thử lại</Button>}
        />
      ) : (
        analysis && (
          <>
            {analysis.status === "FAILED" && !linkWithoutText && (
              <Alert
                type="error"
                showIcon
                message="Lần phân tích gần nhất gặp lỗi"
                description="Bạn có thể phân tích lại để cập nhật kết quả."
              />
            )}
            {analysis.status === "PROCESSING" && (
              <Alert
                type="info"
                showIcon
                message="Minh chứng đang được xử lý"
                action={
                  <Button onClick={load} icon={<ReloadOutlined />}>
                    Cập nhật
                  </Button>
                }
              />
            )}
            <section className="review-panel analysis-review__summary">
              <div className="analysis-review__score">
                {hasScore ? (
                  <Progress
                    type="circle"
                    size={94}
                    percent={score}
                    strokeColor={scoreColor}
                    format={() => (
                      <span>
                        {score}
                        <small>/100</small>
                      </span>
                    )}
                  />
                ) : (
                  <div className="review-score-placeholder">
                    —<small>/100</small>
                  </div>
                )}
                <div>
                  <span className="review-muted">Mức độ phù hợp</span>
                  <h2>
                    {hasScore
                      ? "Điểm đối chiếu nội dung"
                      : "Chưa có điểm phân tích"}
                  </h2>
                  {externalLink ? <Tag color="blue">Liên kết nguồn</Tag> : <StatusTag status={analysis.status} />}
                </div>
              </div>
              <div className="analysis-review__summary-copy">
                <h3>Nhận xét</h3>
                <p>
                  {linkWithoutText
                    ? "Minh chứng được nộp bằng liên kết nguồn. Mở liên kết gốc để kiểm tra tài liệu nhân viên đã nộp."
                    : analysis.summary || "Chưa có nhận xét. Phân tích minh chứng để xem kết quả đối chiếu với nhiệm vụ."}
                </p>
                <small className="review-muted">
                  Kết quả phân tích hỗ trợ tham khảo; việc xác minh minh chứng
                  do người có thẩm quyền thực hiện.
                </small>
              </div>
            </section>
            <div className="analysis-review__layout">
              <section className="review-panel analysis-review__results">
                <Tabs
                  defaultActiveKey="checklist"
                  items={[
                    {
                      key: "checklist",
                      label: `Tiêu chí kiểm tra (${checklist.length})`,
                      children: (
                        <>
                          <div className="review-section-heading">
                            <div>
                              <h2>Đối chiếu tiêu chí</h2>
                              <p>Xem từng tiêu chí và căn cứ nhận xét.</p>
                            </div>
                            <Tag color="blue">
                              {metCount}/{checklist.length} đáp ứng
                            </Tag>
                          </div>
                          {checklist.length ? (
                            <div className="analysis-review__checklist">
                              {checklist.map((item, index) => (
                                <div
                                  className={`analysis-review__criterion ${item.met === false ? "is-unmet" : ""}`}
                                  key={index}
                                >
                                  <span className="analysis-review__criterion-icon">
                                    {item.met === true ? (
                                      <CheckCircleOutlined />
                                    ) : item.met === false ? (
                                      <CloseCircleOutlined />
                                    ) : (
                                      <FileTextOutlined />
                                    )}
                                  </span>
                                  <div>
                                    <strong>
                                      {item.item || `Tiêu chí ${index + 1}`}
                                    </strong>
                                    <small>
                                      {item.met === true
                                        ? "Đáp ứng"
                                        : item.met === false
                                          ? "Cần bổ sung"
                                          : "Chưa xác định"}
                                    </small>
                                    {item.note && <p>{item.note}</p>}
                                    {item.met === false &&
                                      item.deduction != null &&
                                      Number(item.deduction) > 0 && (
                                        <span className="review-warning">
                                          Điểm trừ tham khảo: {item.deduction}
                                        </span>
                                      )}
                                  </div>
                                </div>
                              ))}
                            </div>
                          ) : (
                            <Empty
                              image={Empty.PRESENTED_IMAGE_SIMPLE}
                              description="Chưa có tiêu chí được phân tích"
                            />
                          )}
                        </>
                      ),
                    },
                    {
                      key: "observations",
                      label: "Điểm mạnh & cải thiện",
                      children: (
                        <div className="analysis-review__observations">
                          <div>
                            <h3>
                              <CheckCircleOutlined /> Điểm mạnh
                            </h3>
                            {observations(
                              linkWithoutText ? [] : analysis.strengths,
                              "Chưa ghi nhận điểm mạnh.",
                            )}
                          </div>
                          <div>
                            <h3>Cần cải thiện</h3>
                            {observations(
                              linkWithoutText ? [] : analysis.weaknesses,
                              "Chưa ghi nhận nội dung cần cải thiện.",
                            )}
                          </div>
                        </div>
                      ),
                    },
                  ]}
                />
              </section>
              <aside className="analysis-review__context">
                <section className="review-panel">
                  <div className="review-section-heading">
                    <h2>Nhiệm vụ liên quan</h2>
                    {task && <StatusTag status={task.status} />}
                  </div>
                  {task ? (
                    <>
                      <h3>{task.title}</h3>
                      <dl className="review-facts">
                        <div>
                          <dt>Mã công việc</dt>
                          <dd>{task.work_catalog_code || "—"}</dd>
                        </div>
                        <div>
                          <dt>Hạn xử lý</dt>
                          <dd>{formatDate(task.deadline)}</dd>
                        </div>
                        <div>
                          <dt>Hệ số quy đổi</dt>
                          <dd>{task.conversion_factor ?? "—"}</dd>
                        </div>
                        <div>
                          <dt>Người thực hiện</dt>
                          <dd>
                            {task.assignees
                              ?.map((person) => person.full_name)
                              .join(", ") || "—"}
                          </dd>
                        </div>
                      </dl>
                      {task.description && (
                        <details className="review-details">
                          <summary>Mô tả nhiệm vụ</summary>
                          <p>{task.description}</p>
                        </details>
                      )}
                    </>
                  ) : (
                    <p className="review-muted">
                      {taskError
                        ? "Không tải được thông tin nhiệm vụ. Hãy thử tải lại trang."
                        : "Minh chứng chưa gắn với nhiệm vụ."}
                    </p>
                  )}
                </section>
                <section className="review-panel analysis-review__document">
                  <div className="review-section-heading">
                    <div>
                      <h2>
                        {externalLink ? <LinkOutlined /> : <FileTextOutlined />}{" "}
                        {externalLink ? "Liên kết minh chứng gốc" : "Nội dung trích xuất"}
                      </h2>
                      <p>{externalLink ? "Tài liệu nhân viên đã nộp để đối chiếu, xác minh." : "Văn bản dùng làm căn cứ phân tích."}</p>
                    </div>
                  </div>
                  {!externalLink && (
                    <div className="analysis-review__source">
                      <h3>{analysis.file_name || "Tệp minh chứng gốc"}</h3>
                      <EvidenceSourceButton evidence={analysis} type="primary" />
                      <p className="review-muted">Tải tệp nhân viên đã nộp để xem đầy đủ nội dung và định dạng gốc.</p>
                    </div>
                  )}
                  {externalLink && (
                    <div className="analysis-review__source">
                      <h3>{analysis.file_name || "Minh chứng đã nộp"}</h3>
                      {sourceUrl ? (
                        <>
                          <a href={sourceUrl} target="_blank" rel="noopener noreferrer">{sourceUrl}</a>
                          <Button type="primary" icon={<LinkOutlined />} href={sourceUrl} target="_blank" rel="noopener noreferrer">
                            Mở liên kết gốc
                          </Button>
                        </>
                      ) : (
                        <Alert type="warning" showIcon message="Liên kết nguồn chưa hợp lệ. Vui lòng kiểm tra lại minh chứng đã nộp." />
                      )}
                      <p className="review-muted">Mở liên kết để xem hoặc tải tài liệu từ trang nguồn. Nếu tài liệu giới hạn quyền truy cập, người nộp cần cấp quyền xem cho người đánh giá.</p>
                      {linkWithoutText && <p className="review-muted">Hệ thống chưa trích xuất nội dung từ liên kết này. Để phân tích nội dung, hãy nộp tệp tài liệu tương ứng.</p>}
                    </div>
                  )}
                  {analysis.extracted_text ? (
                    <pre>{analysis.extracted_text}</pre>
                  ) : !externalLink ? (
                    <Empty
                      image={Empty.PRESENTED_IMAGE_SIMPLE}
                      description="Chưa có nội dung trích xuất"
                    />
                  ) : null}
                </section>
              </aside>
            </div>
          </>
        )
      )}
    </div>
  );
}
