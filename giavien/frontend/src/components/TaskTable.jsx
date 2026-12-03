import { Avatar, Badge, Table, Tooltip } from "antd";
import { UserOutlined } from "@ant-design/icons";
import { useState } from "react";
import StatusTag from "./StatusTag";
import TaskDetailDrawer from "./TaskDetailDrawer";
import { formatDate } from "../utils/formatters";

export default function TaskTable({
  data = [],
  currentUserId,
  loading = false,
  canScore = false,
  assignableUserIds = new Set(),
  onScoreAssignment,
  onStatusChange,
  onEditTask,
}) {
  const [selected, setSelected] = useState(null);

  const selectedTask =
    data.find((task) => task.id === selected?.id) || selected;
  const handleStatusChange = async (taskId, payload) => {
    const updated = await onStatusChange(taskId, payload);
    if (updated?.id === taskId) {
      setSelected((current) => (current?.id === taskId ? updated : current));
    }
    return updated;
  };

  const columns = [
    {
      title: "Nhiệm vụ",
      dataIndex: "title",
      render: (text, record) => (
        <div>
          <div style={{ fontWeight: 600, color: "#1e293b" }}>{text}</div>
          {record.description && (
            <div
              style={{
                fontSize: 12,
                color: "#94a3b8",
                marginTop: 2,
                overflow: "hidden",
                textOverflow: "ellipsis",
                whiteSpace: "nowrap",
                maxWidth: 300,
              }}
            >
              {record.description}
            </div>
          )}
        </div>
      ),
    },
    {
      title: "Trạng thái",
      dataIndex: "status",
      width: 150,
      render: (value) => <StatusTag status={value} />,
    },
    {
      title: "Mã công việc",
      dataIndex: "work_catalog_code",
      width: 120,
      align: "center",
    },
    {
      title: "Hạn xử lý",
      dataIndex: "deadline",
      width: 120,
      render: (v, record) => (
        <span
          style={{
            color: record.status === "OVERDUE" ? "#dc2626" : "inherit",
            fontWeight: record.status === "OVERDUE" ? 700 : 400,
          }}
        >
          {formatDate(v)}
        </span>
      ),
    },
    {
      title: "Người nhận",
      width: 130,
      render: (_, record) => {
        const count = record.assignees?.length || 0;
        if (count === 0) return <span style={{ color: "#94a3b8" }}>—</span>;
        return (
          <Avatar.Group maxCount={3} size={28}>
            {record.assignees.map((a) => (
              <Tooltip key={a.user_id} title={a.full_name}>
                <Avatar
                  size={28}
                  icon={<UserOutlined />}
                  style={{
                    background: "#fff0ef",
                    color: "#d31a1a",
                    fontSize: 12,
                  }}
                />
              </Tooltip>
            ))}
          </Avatar.Group>
        );
      },
    },
    {
      title: "Minh chứng",
      dataIndex: "evidence_count",
      width: 100,
      align: "center",
      render: (v) =>
        v > 0 ? (
          <Badge count={v} color="#d31a1a" />
        ) : (
          <span style={{ color: "#94a3b8" }}>0</span>
        ),
    },
  ];

  return (
    <>
      <Table
        rowKey="id"
        loading={loading}
        dataSource={data}
        columns={columns}
        pagination={{ pageSize: 10, showSizeChanger: false }}
        scroll={{ x: 700 }}
        onRow={(record) => ({
          onClick: () => setSelected(record),
          style: { cursor: "pointer" },
        })}
        rowClassName={(record) =>
          selected?.id === record.id ? "task-row--selected" : ""
        }
      />

      <TaskDetailDrawer
        task={selectedTask}
        open={!!selected}
        onClose={() => setSelected(null)}
        currentUserId={currentUserId}
        onStatusChange={onStatusChange ? handleStatusChange : undefined}
        canScore={canScore}
        assignableUserIds={assignableUserIds}
        onScoreAssignment={onScoreAssignment}
        onEditTask={onEditTask}
      />
    </>
  );
}
