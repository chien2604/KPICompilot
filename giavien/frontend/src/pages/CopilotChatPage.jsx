import {
  Button,
  Alert,
  DatePicker,
  Form,
  Input,
  Modal,
  Select,
  Tooltip,
  message,
} from "antd";
import {
  CheckCircleOutlined,
  ClockCircleOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  TrophyOutlined,
} from "@ant-design/icons";
import { useEffect, useRef, useState } from "react";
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
  const [sidebarLoading, setSidebarLoading] = useState(true);
  const [historyError, setHistoryError] = useState(false);
  const sending = useRef(false);
  const [conversations, setConversations] = useState([]);
  const [activeId, setActiveId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [sidebarOpen, setSidebarOpen] = useState(() => window.innerWidth > 800);
  const [dashboard, setDashboard] = useState(null);
  const [taskForm] = Form.useForm();
  const [taskFormOpen, setTaskFormOpen] = useState(false);
  const [taskSubmitting, setTaskSubmitting] = useState(false);
  const [assignableUsers, setAssignableUsers] = useState([]);
  const [workCatalog, setWorkCatalog] = useState([]);
  const [catalogLoading, setCatalogLoading] = useState(false);

  useEffect(() => {
    const media = window.matchMedia("(max-width: 800px)");
    const closeHistory = (event) => {
      if (event.matches) setSidebarOpen(false);
    };
    media.addEventListener("change", closeHistory);
    return () => media.removeEventListener("change", closeHistory);
  }, []);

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
    } catch {
      message.error("Không tạo được hội thoại. Vui lòng thử lại.");
    } finally {
      setSidebarLoading(false);
    }
  };

  /** Khởi tạo dữ liệu ban đầu của màn hình hội thoại. */
  const bootstrap = async () => {
    setSidebarLoading(true);
    setHistoryError(false);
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
      setHistoryError(true);
    } finally {
      setSidebarLoading(false);
    }
  };

  useEffect(() => {
    bootstrap();
    kpiApi
      .dashboard()
      .then(setDashboard)
      .catch(() => setDashboard(null));
  }, [user?.user_id]);

  const taskCompletion = dashboard
    ? dashboard.task_total
      ? Math.round((dashboard.task_completed / dashboard.task_total) * 100)
      : 0
    : null;
  const suggestions = [
    "Phân tích kết quả KPI của đơn vị",
    "Đơn vị nào đang có rủi ro?",
    "Vì sao có nhiệm vụ quá hạn?",
    "Gợi ý nội dung giao ban tuần",
  ];

  /** Gửi nội dung hội thoại và cập nhật giao diện. */
  const send = async (question) => {
    if (sending.current || sidebarLoading) return false;
    sending.current = true;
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
        const conversation = await conversationApi.create({});
        conversationId = conversation.conversation_id;
        setActiveId(conversationId);
      }
      const response = await chatbotApi.send({
        conversation_id: conversationId,
        message: question,
      });
      setMessages((items) => [
        ...items,
        {
          message_id: `reply-${Date.now()}`,
          role: "assistant",
          content: response.answer,
          metadata_json: { sources: response.sources, action: response.action },
        },
      ]);
      const refresh = await Promise.allSettled([
        loadConversation(response.conversation_id || conversationId),
        loadConversations(),
      ]);
      if (refresh.some((result) => result.status === "rejected"))
        message.warning(
          "Đã nhận phản hồi. Lịch sử chưa đồng bộ, bạn có thể tải lại sau.",
        );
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
      return true;
    } catch (error) {
      message.error(error.response?.data?.detail || "Không gọi được trợ lý.");
      setMessages((items) => [
        ...items,
        {
          message_id: `error-${Date.now()}`,
          conversation_id: activeId,
          role: "assistant",
          isError: true,
          content:
            error.response?.data?.detail ||
            "Không kết nối được trợ lý. Bạn có thể gửi lại câu hỏi bên dưới.",
          created_at: new Date().toISOString(),
        },
      ]);
      return false;
    } finally {
      sending.current = false;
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
    setSidebarLoading(true);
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
    } finally {
      setSidebarLoading(false);
    }
  };

  return (
    <div className="page assistant-page">
      <header className="assistant-page__header">
        <div>
          <span className="assistant-thread__eyebrow">KHÔNG GIAN LÀM VIỆC</span>
          <h1>Trợ lý công việc</h1>
          <p>Trao đổi, tra cứu và theo dõi dữ liệu điều hành.</p>
        </div>
        <Tooltip
          title={
            sidebarOpen ? "Ẩn danh sách hội thoại" : "Hiện danh sách hội thoại"
          }
        >
          <Button
            aria-label={
              sidebarOpen ? "Ẩn lịch sử hội thoại" : "Hiện lịch sử hội thoại"
            }
            icon={sidebarOpen ? <MenuFoldOutlined /> : <MenuUnfoldOutlined />}
            onClick={() => setSidebarOpen((v) => !v)}
          />
        </Tooltip>
      </header>
      <div className="assistant-page__metrics">
        <span>
          <TrophyOutlined />
          <small>KPI trung bình</small>
          <strong>
            {dashboard?.avg_kpi ?? "—"}
            <em>/100</em>
          </strong>
        </span>
        <span>
          <CheckCircleOutlined />
          <small>Nhiệm vụ hoàn thành</small>
          <strong>{taskCompletion == null ? "—" : `${taskCompletion}%`}</strong>
        </span>
        <span className={dashboard?.task_overdue > 0 ? "is-warning" : ""}>
          <ClockCircleOutlined />
          <small>Nhiệm vụ quá hạn</small>
          <strong>{dashboard?.task_overdue ?? "—"}</strong>
        </span>
      </div>
      {historyError && (
        <Alert
          type="warning"
          showIcon
          message="Chưa tải được lịch sử hội thoại"
          action={
            <Button onClick={bootstrap} disabled={loading || sidebarLoading}>
              Thử lại
            </Button>
          }
        />
      )}
      <div
        className={`assistant-page__layout ${sidebarOpen ? "" : "assistant-page__layout--collapsed"}`}
      >
        {sidebarOpen && (
          <ConversationSidebar
            conversations={conversations}
            activeId={activeId}
            loading={sidebarLoading}
            disabled={loading || sidebarLoading || taskSubmitting}
            onCreate={() => createConversation()}
            onSelect={async (conversationId) => {
              setSidebarLoading(true);
              try {
                await loadConversation(conversationId);
                if (window.innerWidth <= 800) setSidebarOpen(false);
              } catch {
                message.error("Không tải được hội thoại");
              } finally {
                setSidebarLoading(false);
              }
            }}
            onDelete={removeConversation}
          />
        )}
        <section className="assistant-page__chat">
          <div className="assistant-page__chat-heading">
            <div>
              <strong>
                {conversations.find((item) => item.conversation_id === activeId)
                  ?.title || "Cuộc hội thoại mới"}
              </strong>
              <span>
                {sidebarLoading
                  ? "Đang tải hội thoại…"
                  : "KPI · Nhiệm vụ · Minh chứng"}
              </span>
            </div>
            <span className="assistant-page__context-label">
              Dữ liệu theo quyền truy cập
            </span>
          </div>
          <ChatBox
            messages={messages}
            onSend={send}
            loading={loading}
            disabled={sidebarLoading || taskSubmitting}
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
        </section>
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
    </div>
  );
}
