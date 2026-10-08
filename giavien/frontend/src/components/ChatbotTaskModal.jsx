import { useEffect, useState } from "react";
import { DatePicker, Form, Input, Modal, Select, message } from "antd";
import { authApi } from "../api/authApi";
import { chatbotApi } from "../api/chatbotApi";
import { kpiApi } from "../api/kpiApi";

/** Biểu mẫu xác nhận giao việc; chatbot không tự tạo nhiệm vụ trước bước này. */
export default function ChatbotTaskModal({
  open,
  conversationId,
  onClose,
  onCreated,
}) {
  const [form] = Form.useForm();
  const [assignableUsers, setAssignableUsers] = useState([]);
  const [workCatalog, setWorkCatalog] = useState([]);
  const [catalogLoading, setCatalogLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!open) return;
    authApi
      .assignableUsers()
      .then(setAssignableUsers)
      .catch(() => {
        setAssignableUsers([]);
        message.error("Không tải được danh sách người nhận nhiệm vụ.");
      });
  }, [open]);

  const selectAssignees = async (userIds) => {
    form.setFieldValue("work_catalog_item_id", undefined);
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

  const submit = async () => {
    try {
      const values = await form.validateFields();
      setSubmitting(true);
      await chatbotApi.createTask({
        ...values,
        conversation_id: conversationId,
        deadline: values.deadline.format("YYYY-MM-DD"),
      });
      form.resetFields();
      setWorkCatalog([]);
      onClose();
      message.success("Đã tạo và giao nhiệm vụ.");
      try {
        await onCreated?.();
      } catch {
        message.warning(
          "Nhiệm vụ đã được tạo, nhưng chưa tải lại được hội thoại.",
        );
      }
    } catch (error) {
      if (!error.errorFields) {
        message.error(
          error.response?.data?.detail || "Không tạo được nhiệm vụ.",
        );
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      title="Tạo nhiệm vụ mới"
      open={open}
      onCancel={onClose}
      onOk={submit}
      okText="Tạo"
      cancelText="Hủy"
      confirmLoading={submitting}
      zIndex={1100}
      okButtonProps={{ disabled: !conversationId || !assignableUsers.length }}
    >
      <Form form={form} layout="vertical">
        <Form.Item
          name="assigned_user_ids"
          label={`Giao cho (${assignableUsers.length} người trong phạm vi quyền)`}
          rules={[
            { required: true, message: "Vui lòng chọn người nhận việc." },
          ]}
          help={
            assignableUsers.length === 0
              ? "Chưa có tài khoản đang hoạt động trong phạm vi được giao. Quản trị viên cần cấu hình và kích hoạt tài khoản người nhận."
              : undefined
          }
        >
          <Select
            mode="multiple"
            showSearch
            optionFilterProp="label"
            placeholder="Chọn người nhận việc theo đơn vị..."
            options={assignableUsers.map((person) => ({
              value: person.id,
              label: `${person.full_name} — ${person.position_title || ""}`,
            }))}
            onChange={selectAssignees}
          />
        </Form.Item>
        <Form.Item
          name="work_catalog_item_id"
          label="Mã sản phẩm/công việc theo Quyết định 283"
          rules={[{ required: true, message: "Vui lòng chọn mã công việc." }]}
        >
          <Select
            showSearch
            optionFilterProp="label"
            loading={catalogLoading}
            disabled={!workCatalog.length}
            placeholder={
              assignableUsers.length
                ? "Chọn người nhận trước để tải danh mục phù hợp"
                : "Cần có người nhận đã kích hoạt để chọn mã công việc"
            }
            options={workCatalog.map((item) => ({
              value: item.id,
              label: `${item.code} · ${item.name}`,
            }))}
            onChange={(id) => {
              const item = workCatalog.find((row) => row.id === id);
              if (item)
                form.setFieldsValue({
                  title: item.name,
                  description: `${item.details || ""}\nSản phẩm đầu ra: ${item.output || ""}`,
                });
            }}
          />
        </Form.Item>
        <Form.Item
          name="title"
          label="Tên nhiệm vụ"
          rules={[{ required: true, message: "Vui lòng nhập tên nhiệm vụ." }]}
        >
          <Input />
        </Form.Item>
        <Form.Item
          name="deadline"
          label="Hạn xử lý (Deadline)"
          rules={[{ required: true, message: "Vui lòng chọn hạn xử lý." }]}
        >
          <DatePicker
            style={{ width: "100%" }}
            format="DD/MM/YYYY"
            placeholder="Chọn ngày..."
          />
        </Form.Item>
        <Form.Item name="description" label="Mô tả">
          <Input.TextArea rows={3} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
