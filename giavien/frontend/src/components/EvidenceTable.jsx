import { Button, Progress, Space, Table, Tag } from "antd";
import { CheckOutlined, CloseOutlined, EyeOutlined, LinkOutlined } from "@ant-design/icons";
import { Link } from "react-router-dom";
import { formatDate, normalizePercentScore } from "../utils/formatters";
import { getEvidenceSourceUrl } from "../utils/evidenceSources";
import EvidenceSourceButton from "./EvidenceSourceButton";

/** Kết xuất thành phần giao diện và xử lý dữ liệu liên quan. */
export default function EvidenceTable({
  data = [],
  loading = false,
  onVerify,
}) {
  const verificationLabels = {
    PENDING_REVIEW: "Chờ xác minh",
    VERIFIED: "Đã xác minh",
    REJECTED: "Từ chối",
    DRAFT: "Bản nháp",
  };
  const verificationColors = {
    PENDING_REVIEW: "gold",
    VERIFIED: "green",
    REJECTED: "red",
    DRAFT: "default",
  };

  return (
    <Table
      className="evidence-table"
      rowKey="id"
      loading={loading}
      dataSource={data}
      tableLayout="fixed"
      scroll={{ x: 1100 }}
      pagination={{ pageSize: 10, showSizeChanger: false }}
      rowClassName={() => "evidence-table-row"}
      columns={[
        {
          title: "Sản phẩm",
          dataIndex: "file_name",
          ellipsis: true,
          render: (value, row) =>
            getEvidenceSourceUrl(row) ? (
              <a
                className="evidence-file-name"
                href={getEvidenceSourceUrl(row)}
                target="_blank"
                rel="noopener noreferrer"
                title={value}
              >
                <LinkOutlined /> {value}
              </a>
            ) : (
              <span className="evidence-file-name" title={value}>
                {value}
              </span>
            ),
        },
        {
          title: "Mã việc",
          dataIndex: "task_id",
          width: 88,
          align: "center",
          render: (value) => <span className="evidence-number">#{value}</span>,
        },
        {
          title: "Xác minh",
          dataIndex: "verification_status",
          width: 138,
          align: "center",
          render: (value) => (
            <Tag
              color={verificationColors[value]}
              className="evidence-status-tag"
            >
              {verificationLabels[value] || value || "Bản nháp"}
            </Tag>
          ),
        },
        {
          title: "Phù hợp",
          dataIndex: "ai_relevance_score",
          width: 180,
          align: "center",
          render: (value, row) => {
            if (row.source_type === "EXTERNAL_LINK" && !row.extracted_text) {
              return <Tag>Chưa trích xuất</Tag>;
            }
            if (value == null) {
              return <Tag>Chưa phân tích</Tag>;
            }
            const score = normalizePercentScore(value);
            return (
              <div className="evidence-score">
                <Progress
                  percent={score}
                  size="small"
                  showInfo={false}
                  strokeColor={
                    score >= 85
                      ? "#16a34a"
                      : score >= 65
                        ? "#f59e0b"
                        : "#ef4444"
                  }
                />
                <span>{score}%</span>
              </div>
            );
          },
        },
        {
          title: "Ngày tạo",
          dataIndex: "created_at",
          width: 130,
          align: "center",
          render: formatDate,
        },
        {
          title: "",
          width: 360,
          align: "center",
          render: (_, row) => (
            <Space>
              <EvidenceSourceButton evidence={row} />
              <Link to={`/evidences/${row.id}/analysis`}>
                <Button
                  className="evidence-analysis-button"
                  icon={<EyeOutlined />}
                >
                  Phân tích
                </Button>
              </Link>
              {onVerify && row.verification_status === "PENDING_REVIEW" && (
                <>
                  <Button
                    type="primary"
                    icon={<CheckOutlined />}
                    onClick={() => onVerify(row.id, "VERIFIED")}
                  />
                  <Button
                    danger
                    icon={<CloseOutlined />}
                    onClick={() => onVerify(row.id, "REJECTED")}
                  />
                </>
              )}
            </Space>
          ),
        },
      ]}
    />
  );
}
