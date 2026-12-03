import {
  Button,
  Card,
  Checkbox,
  DatePicker,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Tabs,
  Tag,
  Typography,
  message,
} from "antd";
import {
  FilterOutlined,
  PlusOutlined,
  ReloadOutlined,
  SaveOutlined,
  UserOutlined,
} from "@ant-design/icons";
import { useEffect, useMemo, useState } from "react";
import dayjs from "dayjs";
import { taskApi } from "../api/taskApi";
import { authApi } from "../api/authApi";
import { useAuth } from "../contexts/AuthContext";
import { kpiApi } from "../api/kpiApi";
import TaskTable from "../components/TaskTable";

const STATUS_OPTIONS = [
  { value: "VERIFIED", label: "Đã xác minh", color: "#16a34a" },
  { value: "SUBMITTED", label: "Chờ xác minh", color: "#2563eb" },
  { value: "IN_PROGRESS", label: "Đang thực hiện", color: "#f59e0b" },
  { value: "NOT_STARTED", label: "Chưa bắt đầu", color: "#64748b" },
  { value: "OVERDUE", label: "Quá hạn", color: "#dc2626" },
];

/** Kết xuất thành phần giao diện và xử lý dữ liệu liên quan. */
export default function TasksPage() {
  const { user } = useAuth();
  const myId = user?.user_id;
  const canAssign =
    !user?.is_admin &&
    ["UBND_AUTHORITY", "UNIT_HEAD", "UNIT_DEPUTY"].includes(
      user?.organization_role,
    );

  // Danh sách người có thể giao việc (theo phân quyền)
  const [assignableUsers, setAssignableUsers] = useState([]);
  const [workCatalog, setWorkCatalog] = useState([]);
  const [catalogLoading, setCatalogLoading] = useState(false);

  // Tasks của mình (được giao cho mình)
  const [myTasks, setMyTasks] = useState([]);
  // Tasks mình đã tạo (giao cho cấp dưới)
  const [assignedTasks, setAssignedTasks] = useState([]);
  // Toàn bộ tasks của cơ quan (Chỉ giám đốc)
  const [allTasks, setAllTasks] = useState([]);

  const [open, setOpen] = useState(false);
  const [editTaskId, setEditTaskId] = useState(null);
  const [scoreModal, setScoreModal] = useState(null); // { taskId, userId, userName }
  const [form] = Form.useForm();
  const [scoreForm] = Form.useForm();
  const qualityException = Form.useWatch(
    "objective_quality_exception",
    scoreForm,
  );
  const delayException = Form.useWatch("objective_delay_exception", scoreForm);

  // Bộ lọc
  const [filterStatus, setFilterStatus] = useState(null);
  const [filterDateRange, setFilterDateRange] = useState(null);

  // Tab đang active
  const [activeTab, setActiveTab] = useState("mine");

  /* ── Tải dữ liệu ─────────────────────────────── */
  /** Nạp đồng thời toàn bộ dữ liệu cần thiết cho màn hình. */
  const loadAll = () => {
    if (!myId) return;
    // Task được giao cho mình
    taskApi.list({ assigned_user_id: myId }).then(setMyTasks);
    // Task mình đã tạo (giao cho cấp dưới)
    if (canAssign) {
      taskApi.list({ creator_id: myId }).then(setAssignedTasks);
    }
    // Cấp quản lý xem toàn bộ nhiệm vụ trong phạm vi quyền.
    if (canAssign) {
      taskApi.list({}).then(setAllTasks);
    }
  };

  useEffect(() => {
    loadAll();
    authApi
      .assignableUsers()
      .then(setAssignableUsers)
      .catch(() => setAssignableUsers([]));
  }, [myId]);

  /* Dropdown giao việc được nhóm theo đơn vị công tác. */
  const assignedUserOptions = useMemo(() => {
    const byDept = {};
    assignableUsers.forEach((u) => {
      const k = u.department_name || "Khác";
      if (!byDept[k]) byDept[k] = [];
      byDept[k].push({
        value: u.id,
        label: `${u.full_name} — ${u.position_title || ""}`,
      });
    });
    return Object.entries(byDept).map(([label, options]) => ({
      label,
      options,
    }));
  }, [assignableUsers]);

  const workCatalogOptions = useMemo(() => {
    const labels = {
      LEADERSHIP: "Công việc lãnh đạo, quản lý",
      COMMON: "Công việc dùng chung",
      DEPARTMENT: "Công việc theo phòng, đơn vị",
    };
    const groups = {};
    workCatalog.forEach((item) => {
      const label = labels[item.catalog_scope] || item.catalog_scope;
      if (!groups[label]) groups[label] = [];
      groups[label].push({
        value: item.id,
        label: `${item.code} · ${item.name} · Hệ số ${item.conversion_factor}`,
      });
    });
    return Object.entries(groups).map(([label, options]) => ({
      label,
      options,
    }));
  }, [workCatalog]);

  /** Xử lý sự kiện giao diện và cập nhật trạng thái liên quan. */
  const handleAssigneesChange = async (userIds) => {
    form.setFieldValue("assigned_user_ids", userIds);
    form.setFieldValue("work_catalog_item_id", undefined);
    if (!userIds.length) {
      setWorkCatalog([]);
      return;
    }
    setCatalogLoading(true);
    try {
      const catalogs = await Promise.all(
        userIds.map((userId) => kpiApi.workCatalog(userId)),
      );
      const sharedCodes = new Set(catalogs[0].map((item) => item.code));
      catalogs.slice(1).forEach((items) => {
        const codes = new Set(items.map((item) => item.code));
        [...sharedCodes].forEach((code) => {
          if (!codes.has(code)) sharedCodes.delete(code);
        });
      });
      setWorkCatalog(catalogs[0].filter((item) => sharedCodes.has(item.code)));
    } catch {
      setWorkCatalog([]);
      message.error("Không thể tải danh mục công việc phù hợp.");
    } finally {
      setCatalogLoading(false);
    }
  };

  /** Xử lý sự kiện giao diện và cập nhật trạng thái liên quan. */
  const handleCatalogChange = (catalogItemId) => {
    const item = workCatalog.find((entry) => entry.id === catalogItemId);
    if (!item) return;
    form.setFieldsValue({
      work_catalog_item_id: catalogItemId,
      title: item.name,
      description: `${item.details}\nSản phẩm đầu ra: ${item.output}`,
    });
  };

  /* ── Lọc client-side ─────────────────────────── */
  /** Áp dụng các điều kiện lọc nhiệm vụ hiện tại. */
  const applyFilter = (list) => {
    let result = list;
    if (filterStatus) result = result.filter((t) => t.status === filterStatus);
    if (filterDateRange?.[0] && filterDateRange?.[1]) {
      const from = filterDateRange[0].startOf("day");
      const to = filterDateRange[1].endOf("day");
      result = result.filter((t) => {
        if (!t.deadline) return false;
        const d = dayjs(t.deadline);
        return d.isAfter(from) && d.isBefore(to);
      });
    }
    return result;
  };

  const filteredMine = useMemo(
    () => applyFilter(myTasks),
    [myTasks, filterStatus, filterDateRange],
  );
  const filteredAssigned = useMemo(
    () => applyFilter(assignedTasks),
    [assignedTasks, filterStatus, filterDateRange],
  );
  const filteredAll = useMemo(
    () => applyFilter(allTasks),
    [allTasks, filterStatus, filterDateRange],
  );

  const hasFilter = filterStatus || filterDateRange;
  /** Xóa toàn bộ điều kiện lọc nhiệm vụ. */
  const clearFilters = () => {
    setFilterStatus(null);
    setFilterDateRange(null);
  };

  /* ── Tạo/Sửa nhiệm vụ ────────────────────────────── */
  /** Kiểm tra và lưu dữ liệu do người dùng nhập. */
  const saveTask = async () => {
    const values = await form.validateFields();
    const payload = {
      ...values,
      deadline: values.deadline
        ? values.deadline.endOf("day").toISOString()
        : null,
      assigned_user_ids: values.assigned_user_ids || [],
    };

    if (editTaskId) {
      await taskApi.update(editTaskId, payload);
      message.success("Đã cập nhật nhiệm vụ");
    } else {
      await taskApi.create({ ...payload, creator_id: myId });
      message.success("Đã tạo nhiệm vụ");
      setActiveTab("assigned"); // chuyển sang tab đã giao nếu tạo mới
    }

    setOpen(false);
    setEditTaskId(null);
    form.resetFields();
    loadAll();
  };

  /** Xử lý sự kiện giao diện và cập nhật trạng thái liên quan. */
  const handleEditTask = async (task) => {
    setEditTaskId(task.id);
    form.setFieldsValue({
      title: task.title,
      description: task.description,
      work_catalog_item_id: task.work_catalog_item_id,
      deadline: task.deadline ? dayjs(task.deadline) : null,
      assigned_user_ids: task.assignees?.map((a) => a.user_id) || [],
    });
    await handleAssigneesChange(
      task.assignees?.map((assignment) => assignment.user_id) || [],
    );
    form.setFieldValue("work_catalog_item_id", task.work_catalog_item_id);
    setOpen(true);
  };

  /* ── Chấm điểm ───────────────────────────────── */
  /** Kiểm tra và gửi dữ liệu người dùng đã nhập. */
  const submitScore = async () => {
    const values = await scoreForm.validateFields();
    const payload = { ...values };
    delete payload.objective_quality_exception;
    delete payload.objective_delay_exception;
    if (!qualityException) {
      delete payload.quality_exception_reason;
      delete payload.quality_exception_supporting_record;
    }
    if (!delayException) {
      delete payload.delay_exception_reason;
      delete payload.delay_exception_supporting_record;
    }
    try {
      await taskApi.verifyAssignment(
        scoreModal.taskId,
        scoreModal.userId,
        payload,
      );
      message.success(`Đã xác minh sản phẩm của ${scoreModal.userName}`);
      setScoreModal(null);
      scoreForm.resetFields();
      loadAll();
    } catch (error) {
      message.error(
        error.response?.data?.detail || "Không thể xác minh sản phẩm.",
      );
    }
  };

  /* ── Cập nhật trạng thái ─────────────────────── */
  /** Cập nhật dữ liệu được chọn và làm mới giao diện. */
  const updateTaskStatus = async (taskId, payload) => {
    const updated = await taskApi.updateStatus(taskId, payload);
    const replaceTask = (list) =>
      list.map((task) => (task.id === updated.id ? updated : task));
    setMyTasks(replaceTask);
    setAssignedTasks(replaceTask);
    setAllTasks(replaceTask);
    message.success("Đã cập nhật trạng thái công việc");
    return updated;
  };

  /* ── Render bộ lọc (dùng lại ở cả 2 tab) ─────── */
  /** Kết xuất thanh điều khiển lọc nhiệm vụ. */
  const FilterBar = ({ total, shown }) => (
    <Card size="small" className="task-filter-bar" style={{ marginBottom: 16 }}>
      <div className="task-filter-bar__inner">
        <FilterOutlined style={{ color: "#64748b", fontSize: 16 }} />
        <span className="task-filter-bar__title">Lọc theo:</span>

        <div className="task-filter-bar__group">
          <span className="task-filter-bar__label">Trạng thái</span>
          <Space size={8} wrap>
            {STATUS_OPTIONS.map((opt) => (
              <Tag
                key={opt.value}
                className="task-filter-tag"
                style={{
                  borderColor: opt.color,
                  color: filterStatus === opt.value ? "#fff" : opt.color,
                  background:
                    filterStatus === opt.value ? opt.color : `${opt.color}15`,
                  cursor: "pointer",
                  fontSize: 14,
                  padding: "3px 12px",
                  borderRadius: 20,
                  userSelect: "none",
                }}
                onClick={() =>
                  setFilterStatus(filterStatus === opt.value ? null : opt.value)
                }
              >
                {opt.label}
                {filterStatus === opt.value && " ✕"}
              </Tag>
            ))}
          </Space>
        </div>

        <div className="task-filter-bar__group">
          <span className="task-filter-bar__label">Hạn xử lý</span>
          <DatePicker.RangePicker
            value={filterDateRange}
            onChange={setFilterDateRange}
            format="DD/MM/YYYY"
            placeholder={["Từ ngày", "Đến ngày"]}
          />
        </div>

        {hasFilter && (
          <Button
            size="small"
            danger
            type="primary"
            onClick={clearFilters}
            style={{ marginLeft: "auto" }}
          >
            Xóa bộ lọc
          </Button>
        )}
      </div>
      {hasFilter && (
        <div className="task-filter-bar__result">
          Hiển thị <b>{shown}</b> / {total} nhiệm vụ
        </div>
      )}
    </Card>
  );

  /* ── Tab items ───────────────────────────────── */
  const tabItems = [
    {
      key: "mine",
      label: (
        <span>
          <UserOutlined /> Nhiệm vụ phụ trách
          <Tag style={{ marginLeft: 8, borderRadius: 20 }} color="blue">
            {myTasks.length}
          </Tag>
        </span>
      ),
      children: (
        <>
          <FilterBar total={myTasks.length} shown={filteredMine.length} />
          <Card>
            <TaskTable
              data={filteredMine}
              currentUserId={myId}
              onStatusChange={updateTaskStatus}
            />
          </Card>
        </>
      ),
    },
    ...(canAssign
      ? [
          {
            key: "assigned",
            label: (
              <span>
                Nhiệm vụ đã giao
                <Tag style={{ marginLeft: 8, borderRadius: 20 }} color="gold">
                  {assignedTasks.length}
                </Tag>
              </span>
            ),
            children: (
              <>
                <FilterBar
                  total={assignedTasks.length}
                  shown={filteredAssigned.length}
                />
                <Card>
                  <TaskTable
                    data={filteredAssigned}
                    currentUserId={myId}
                    canScore
                    assignableUserIds={
                      new Set(assignableUsers.map((u) => u.id))
                    }
                    onScoreAssignment={(taskId, userId, userName) =>
                      setScoreModal({ taskId, userId, userName })
                    }
                    onStatusChange={updateTaskStatus}
                    onEditTask={handleEditTask}
                  />
                </Card>
              </>
            ),
          },
        ]
      : []),
    ...(canAssign
      ? [
          {
            key: "all",
            label: (
              <span>
                {user?.is_admin
                  ? "Tổng nhiệm vụ toàn tổ chức"
                  : "Tổng nhiệm vụ trong phạm vi quản lý"}
                <Tag
                  style={{ marginLeft: 8, borderRadius: 20 }}
                  color="magenta"
                >
                  {allTasks.length}
                </Tag>
              </span>
            ),
            children: (
              <>
                <FilterBar total={allTasks.length} shown={filteredAll.length} />
                <Card>
                  <TaskTable
                    data={filteredAll}
                    currentUserId={myId}
                    canScore={false} // Lãnh đạo chỉ xem tổng quan, chấm điểm ở phần nhiệm vụ đã giao
                    assignableUserIds={new Set()}
                    onStatusChange={updateTaskStatus}
                    onEditTask={handleEditTask}
                  />
                </Card>
              </>
            ),
          },
        ]
      : []),
  ];

  return (
    <Space direction="vertical" size={18} className="page">
      <div className="page-title-row">
        <Typography.Title level={3} style={{ margin: 0 }}>
          Quản lý Công việc
        </Typography.Title>
        <Space>
          <Button icon={<ReloadOutlined />} onClick={loadAll}>
            Tải lại
          </Button>
          {canAssign && (
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => setOpen(true)}
            >
              Tạo nhiệm vụ
            </Button>
          )}
        </Space>
      </div>

      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        items={tabItems}
        size="large"
        style={{ background: "transparent" }}
      />

      {/* Modal tạo/sửa nhiệm vụ */}
      <Modal
        title={editTaskId ? "Sửa nhiệm vụ" : "Tạo nhiệm vụ mới"}
        open={open}
        onOk={saveTask}
        onCancel={() => {
          setOpen(false);
          setEditTaskId(null);
          form.resetFields();
        }}
        okText={editTaskId ? "Lưu lại" : "Tạo"}
        cancelText="Huỷ"
      >
        <Form
          layout="vertical"
          form={form}
          initialValues={{
            priority: "MEDIUM",
          }}
        >
          <Form.Item
            name="assigned_user_ids"
            label={`Giao cho (${assignableUsers.length} người trong phạm vi quyền)`}
            rules={[
              { required: true, message: "Vui lòng chọn người nhận việc" },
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
              options={assignedUserOptions}
              onChange={handleAssigneesChange}
              placeholder="Chọn người nhận việc theo đơn vị..."
            />
          </Form.Item>
          <Form.Item
            name="work_catalog_item_id"
            label="Mã sản phẩm/công việc theo Quyết định 283"
            rules={[{ required: true, message: "Vui lòng chọn mã công việc" }]}
          >
            <Select
              showSearch
              optionFilterProp="label"
              options={workCatalogOptions}
              loading={catalogLoading}
              disabled={!workCatalog.length}
              onChange={handleCatalogChange}
              placeholder={
                assignableUsers.length
                  ? "Chọn người nhận trước để tải danh mục phù hợp"
                  : "Cần có người nhận đã kích hoạt để chọn mã công việc"
              }
            />
          </Form.Item>
          <Form.Item
            name="title"
            label="Tên nhiệm vụ"
            rules={[{ required: true, message: "Vui lòng nhập tên nhiệm vụ" }]}
          >
            <Input />
          </Form.Item>
          <Form.Item
            name="deadline"
            label="Hạn xử lý (Deadline)"
            rules={[{ required: true, message: "Vui lòng chọn hạn xử lý" }]}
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

      {/* Modal chấm điểm */}
      <Modal
        title={`Đánh giá sản phẩm: ${scoreModal?.userName}`}
        open={!!scoreModal}
        onOk={submitScore}
        onCancel={() => {
          setScoreModal(null);
          scoreForm.resetFields();
        }}
        okText="Lưu đánh giá"
        cancelText="Huỷ"
      >
        <Form layout="vertical" form={scoreForm}>
          <Form.Item
            name="quality_status"
            label="Kết quả chất lượng"
            rules={[{ required: true }]}
          >
            <Select
              options={[
                { value: "PASS", label: "Đạt yêu cầu" },
                { value: "FAIL", label: "Không đạt yêu cầu" },
              ]}
            />
          </Form.Item>
          <Form.Item
            name="major_error_count"
            label="Số lỗi nghiêm trọng"
            initialValue={0}
          >
            <InputNumber min={0} precision={0} style={{ width: "100%" }} />
          </Form.Item>
          <Form.Item name="late_count" label="Số lần trễ hạn" initialValue={0}>
            <InputNumber min={0} precision={0} style={{ width: "100%" }} />
          </Form.Item>
          <Form.Item name="verification_note" label="Ghi chú xác minh">
            <Input.TextArea rows={3} />
          </Form.Item>
          <Form.Item name="objective_quality_exception" valuePropName="checked">
            <Checkbox>Sai sót chất lượng do nguyên nhân khách quan</Checkbox>
          </Form.Item>
          {qualityException && (
            <>
              <Form.Item
                name="quality_exception_reason"
                label="Lý do khách quan về chất lượng"
                rules={[{ required: true, message: "Cần nhập lý do" }]}
              >
                <Input.TextArea rows={2} />
              </Form.Item>
              <Form.Item
                name="quality_exception_supporting_record"
                label="Hồ sơ/căn cứ xác nhận chất lượng"
                rules={[{ required: true, message: "Cần nhập hồ sơ căn cứ" }]}
              >
                <Input />
              </Form.Item>
            </>
          )}
          <Form.Item name="objective_delay_exception" valuePropName="checked">
            <Checkbox>Chậm tiến độ do nguyên nhân khách quan</Checkbox>
          </Form.Item>
          {delayException && (
            <>
              <Form.Item
                name="delay_exception_reason"
                label="Lý do khách quan về tiến độ"
                rules={[{ required: true, message: "Cần nhập lý do" }]}
              >
                <Input.TextArea rows={2} />
              </Form.Item>
              <Form.Item
                name="delay_exception_supporting_record"
                label="Hồ sơ/căn cứ xác nhận tiến độ"
                rules={[{ required: true, message: "Cần nhập hồ sơ căn cứ" }]}
              >
                <Input />
              </Form.Item>
            </>
          )}
          <p style={{ color: "#64748b", fontSize: 13 }}>
            Rule Engine trừ 25% thành phần chất lượng cho mỗi lỗi nghiêm trọng
            và 25% thành phần tiến độ cho mỗi lần trễ. LLM không được sửa các tỷ
            lệ này.
          </p>
        </Form>
      </Modal>
    </Space>
  );
}
