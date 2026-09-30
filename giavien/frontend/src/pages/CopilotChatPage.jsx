import {
  Button,
  Card,
  DatePicker,
  Form,
  Input,
  Modal,
  Progress,
  Select,
  Space,
  Tooltip,
  Typography,
  message,
} from "antd";
import {
  BookOutlined,
  CheckCircleOutlined,
  ClockCircleOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  TrophyOutlined,
} from "@ant-design/icons";
import { useEffect, useState } from "react";
import { chatbotApi } from "../api/chatbotApi";
import { authApi } from "../api/authApi";
import { conversationApi } from "../api/conversationApi";
import { kpiApi } from "../api/kpiApi";
import ChatBox from "../components/ChatBox";
import ConversationSidebar from "../components/ConversationSidebar";
import { useAuth } from "../contexts/AuthContext";

/** Kết xuất thành phần giao diện và xử lý dữ liệu liên quan. */
export default function CopilotChatPage() {
  const { user } = useAuth();
  const [loading, setLoading] = useState(false);
  const [sidebarLoading, setSidebarLoading] = useState(false);
  const [conversations, setConversations] = useState([]);
  const [activeId, setActiveId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [dashboard, setDashboard] = useState(null);
  const [taskForm] = Form.useForm();
  const [taskFormOpen, setTaskFormOpen] = useState(false);
  const [taskSubmitting, setTaskSubmitting] = useState(false);
  const [assignableUsers, setAssignableUsers] = useState([]);
  const [workCatalog, setWorkCatalog] = useState([]);
  const [catalogLoading, setCatalogLoading] = useState(false);

  /** Nạp dữ liệu cần thiết từ API và cập nhật trạng thái giao diện. */
  const loadConversations = async () => {
    const rows = await conversationApi.list();
    setConversations(rows);
    return rows;
  };

  /** Nạp dữ liệu cần thiết từ API và cập nhật trạng thái giao diện. */
  const loadConversation = async (conversationId) => {
    const detail = await conversationApi.get(conversationId);
    setActiveId(detail.conversation.conversation_id);
    setMessages(detail.messages || []);
    return detail;
  };

  /** Tạo dữ liệu mới và cập nhật trạng thái giao diện. */
  const createConversation = async () => {
    setSidebarLoading(true);
    try {
      const conversation = await conversationApi.create({});
      setConversations((items) => [conversation, ...items]);
      setActiveId(conversation.conversation_id);
      setMessages([]);
      return conversation;
    } finally {
      setSidebarLoading(false);
    }
  };

  /** Khởi tạo dữ liệu ban đầu của màn hình hội thoại. */
  const bootstrap = async () => {
    try {
      const rows = await loadConversations();
      if (rows[0]) {
        await loadConversation(rows[0].conversation_id);
      } else {
        // Không tạo hội thoại mặc định; bắt đầu với trạng thái rỗng.
        setActiveId(null);
        setMessages([]);
      }
    } catch (error) {
      message.error("Không tải được lịch sử hội thoại");
    }
  };

  useEffect(() => {
    bootstrap();
    kpiApi
      .dashboard()
      .then(setDashboard)
      .catch(() => setDashboard(null));
  }, [user?.user_id]);

  const taskCompletion = dashboard?.task_total
    ? Math.round((dashboard.task_completed / dashboard.task_total) * 100)
    : 0;
  const suggestions = [
    "Phân tích kết quả KPI của đơn vị",
    "Đơn vị nào đang có rủi ro?",
    "Vì sao có nhiệm vụ quá hạn?",
    "Gợi ý nội dung giao ban tuần",
  ];

  /** Gửi nội dung hội thoại và cập nhật giao diện. */
  const send = async (question) => {
    setLoading(true);
    const optimisticUserMessage = {
      message_id: `local-${Date.now()}`,
      conversation_id: activeId,
      role: "user",
      content: question,
      created_at: new Date().toISOString(),
    };
    setMessages((items) => [...items, optimisticUserMessage]);
    try {
      let conversationId = activeId;
      if (!conversationId) {
        // Chỉ tạo hội thoại khi người dùng gửi tin nhắn đầu tiên.
        const conversation = await createConversation();
        conversationId = conversation.conversation_id;
      }
      const response = await chatbotApi.send({
        conversation_id: conversationId,
        message: question,
      });
      await loadConversation(response.conversation_id || conversationId);
      await loadConversations();
      if (response.action === "CREATE_TASK_FORM") {
        setTaskFormOpen(true);
        authApi
          .assignableUsers()
          .then(setAssignableUsers)
          .catch(() =>
            message.error(
              "Không tải được danh sách người có thể nhận nhiệm vụ.",
            ),
          );
      }
    } catch (error) {
      message.error(
        error.response?.data?.detail || "Không gọi được AI Copilot.",
      );
      setMessages((items) => [
        ...items,
        {
          message_id: `error-${Date.now()}`,
          conversation_id: activeId,
          role: "assistant",
          content:
            error.response?.data?.detail || "Chưa gọi được chatbot backend.",
          created_at: new Date().toISOString(),
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  /** Tải mã công việc phù hợp với tất cả người được giao. */
  const selectAssignees = async (userIds) => {
    taskForm.setFieldValue("work_catalog_item_id", undefined);
    setWorkCatalog([]);
    if (!userIds.length) return;
    setCatalogLoading(true);
    try {
      const lists = await Promise.all(
        userIds.map((id) => kpiApi.workCatalog(id)),
      );
      const sharedCodes = new Set(lists[0].map((item) => item.code));
      lists.slice(1).forEach((items) => {
        const codes = new Set(items.map((item) => item.code));
        [...sharedCodes].forEach((code) => {
          if (!codes.has(code)) sharedCodes.delete(code);
        });
      });
      setWorkCatalog(lists[0].filter((item) => sharedCodes.has(item.code)));
    } catch {
      message.error("Không tải được danh mục công việc phù hợp.");
    } finally {
      setCatalogLoading(false);
    }
  };

  /** Xác nhận biểu mẫu và tạo nhiệm vụ qua API có kiểm quyền. */
  const submitTask = async () => {
    try {
      const values = await taskForm.validateFields();
      setTaskSubmitting(true);
      await chatbotApi.createTask({
        ...values,
        conversation_id: activeId,
        deadline: values.deadline?.format("YYYY-MM-DD"),
      });
      setTaskFormOpen(false);
      taskForm.resetFields();
      await loadConversation(activeId);
      await loadConversations();
      message.success("Đã tạo và giao nhiệm vụ.");
    } catch (error) {
      if (!error.errorFields) {
        message.error(
          error.response?.data?.detail || "Không tạo được nhiệm vụ.",
        );
      }
    } finally {
      setTaskSubmitting(false);
    }
  };

  /** Xóa dữ liệu được chọn sau khi gọi API. */
  const removeConversation = async (conversationId) => {
    try {
      await conversationApi.remove(conversationId);
      const rows = await loadConversations();
      if (activeId === conversationId) {
        if (rows[0]) {
          await loadConversation(rows[0].conversation_id);
        } else {
          // Không còn hội thoại nên đưa giao diện về trạng thái rỗng.
          setActiveId(null);
          setMessages([]);
        }
      }
    } catch (error) {
      message.error("Không xóa được hội thoại");
    }
  };

  return (
    <Space direction="vertical" size={18} className="page">
      <div className="page-intro">
        <div>
          <Typography.Title level={3}>AI Copilot Chat</Typography.Title>
          <Typography.Text>
            Trợ lý phân tích KPI, tiến độ nhiệm vụ và dữ liệu điều hành
          </Typography.Text>
        </div>
        <Tooltip
          title={
            sidebarOpen ? "Ẩn danh sách hội thoại" : "Hiện danh sách hội thoại"
          }
        >
          <Button
            icon={sidebarOpen ? <MenuFoldOutlined /> : <MenuUnfoldOutlined />}
            onClick={() => setSidebarOpen((v) => !v)}
          />
        </Tooltip>
      </div>
      <div
        className={`copilot-layout ${sidebarOpen ? "" : "copilot-layout--collapsed"}`}
      >
        {sidebarOpen && (
          <ConversationSidebar
            conversations={conversations}
            activeId={activeId}
            loading={sidebarLoading}
            onCreate={() => createConversation()}
            onSelect={(conversationId) =>
              loadConversation(conversationId).catch(() =>
                message.error("Không tải được hội thoại"),
              )
            }
            onDelete={removeConversation}
          />
        )}
        <Card className="copilot-chat-card">
          <ChatBox
            messages={messages}
            onSend={send}
            loading={loading}
            suggestions={suggestions}
            onAction={() => {
              setTaskFormOpen(true);
              authApi
                .assignableUsers()
                .then(setAssignableUsers)
                .catch(() =>
                  message.error(
                    "Không tải được danh sách người có thể nhận nhiệm vụ.",
                  ),
                );
            }}
          />
        </Card>
        <aside className="copilot-context-panel">
          <div className="copilot-context-panel__title">Thông tin nhanh</div>
          <div className="copilot-context-metric">
            <span className="copilot-context-metric__icon copilot-context-metric__icon--green">
              <TrophyOutlined />
            </span>
            <small>Điểm KPI hiện tại</small>
            <strong>
              {dashboard?.avg_kpi ?? "—"}
              <em>/100</em>
            </strong>
          </div>
          <div className="copilot-context-metric">
            <span className="copilot-context-metric__icon copilot-context-metric__icon--blue">
              <CheckCircleOutlined />
            </span>
            <small>Tiến độ nhiệm vụ</small>
            <strong>
              {taskCompletion}
              <em>%</em>
            </strong>
            <Progress percent={taskCompletion} showInfo={false} size="small" />
          </div>
          <div className="copilot-context-metric">
            <span className="copilot-context-metric__icon copilot-context-metric__icon--orange">
              <ClockCircleOutlined />
            </span>
            <small>Nhiệm vụ quá hạn</small>
            <strong>
              {dashboard?.task_overdue ?? "—"}
              <em> nhiệm vụ</em>
            </strong>
          </div>
          <div className="copilot-reference-list">
            <div className="copilot-context-panel__title">
              Tài liệu tham chiếu
            </div>
            <span>
              <BookOutlined /> Nghị định 335/2025/NĐ-CP
            </span>
            <span>
              <BookOutlined /> Quy định đánh giá KPI
            </span>
            <span>
              <BookOutlined /> Dữ liệu nhiệm vụ và minh chứng
            </span>
          </div>
        </aside>
      </div>
      <Modal
        title="Giao nhiệm vụ qua chatbot"
        open={taskFormOpen}
        onOk={submitTask}
        onCancel={() => setTaskFormOpen(false)}
        okText="Tạo nhiệm vụ"
        cancelText="Hủy"
        confirmLoading={taskSubmitting}
      >
        <Form
          form={taskForm}
          layout="vertical"
          initialValues={{ priority: "MEDIUM" }}
        >
          <Form.Item
            name="assigned_user_ids"
            label="Người thực hiện"
            rules={[
              { required: true, message: "Vui lòng chọn người thực hiện." },
            ]}
          >
            <Select
              mode="multiple"
              showSearch
              optionFilterProp="label"
              options={assignableUsers.map((person) => ({
                value: person.id,
                label: `${person.full_name} — ${person.position_title || ""}`,
              }))}
              onChange={selectAssignees}
              placeholder="Chọn người được giao"
            />
          </Form.Item>
          <Form.Item
            name="work_catalog_item_id"
            label="Mã công việc theo Quyết định 283"
            rules={[{ required: true, message: "Vui lòng chọn mã công việc." }]}
          >
            <Select
              showSearch
              optionFilterProp="label"
              loading={catalogLoading}
              disabled={!workCatalog.length}
              options={workCatalog.map((item) => ({
                value: item.id,
                label: `${item.code} · ${item.name}`,
              }))}
              onChange={(id) => {
                const item = workCatalog.find((row) => row.id === id);
                if (item)
                  taskForm.setFieldsValue({
                    title: item.name,
                    description: `${item.details}\nSản phẩm đầu ra: ${item.output}`,
                  });
              }}
              placeholder="Chọn người nhận trước"
            />
          </Form.Item>
          <Form.Item
            name="title"
            label="Tên nhiệm vụ"
            rules={[{ required: true, message: "Vui lòng nhập tên nhiệm vụ." }]}
          >
            <Input />
          </Form.Item>
          <Form.Item name="description" label="Mô tả">
            <Input.TextArea rows={3} />
          </Form.Item>
          <Form.Item
            name="deadline"
            label="Hạn xử lý"
            rules={[{ required: true, message: "Vui lòng chọn hạn xử lý." }]}
          >
            <DatePicker style={{ width: "100%" }} format="DD/MM/YYYY" />
          </Form.Item>
          <Form.Item name="priority" label="Mức ưu tiên">
            <Select
              options={[
                { value: "LOW", label: "Thấp" },
                { value: "MEDIUM", label: "Trung bình" },
                { value: "HIGH", label: "Cao" },
              ]}
            />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  );
}
