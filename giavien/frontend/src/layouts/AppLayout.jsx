import {
  BarChartOutlined,
  FileDoneOutlined,
  FileSearchOutlined,
  HeatMapOutlined,
  LogoutOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  ProfileOutlined,
  ProjectOutlined,
  RobotOutlined,
  SettingOutlined,
  TeamOutlined,
  UserOutlined,
  LockOutlined,
  BellOutlined,
  CalendarOutlined,
} from "@ant-design/icons";
import {
  Avatar,
  Button,
  Drawer,
  Empty,
  Grid,
  Layout,
  Menu,
  Popover,
  Tooltip,
  Modal,
  Input,
  Form,
  message,
} from "antd";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { useState } from "react";
import { useAuth } from "../contexts/AuthContext";
import { authApi } from "../api/authApi";
import FloatingCopilot from "../components/FloatingCopilot";
import BrandMark from "../components/BrandMark";
import HeaderInternalChat from "../components/HeaderInternalChat";
import { useEvaluationData } from "../contexts/EvaluationDataContext";
import { currentEvaluationMonth } from "../utils/evaluationData";

const { Header, Sider, Content } = Layout;

const WEEKDAYS = [
  "Chủ nhật",
  "Thứ hai",
  "Thứ ba",
  "Thứ tư",
  "Thứ năm",
  "Thứ sáu",
  "Thứ bảy",
];

const ORGANIZATION_ROLE_TAG = {
  ADMIN: { label: "Quản trị viên", color: "red" },
  LEADERSHIP: { label: "Lãnh đạo phường", color: "gold" },
  UBND_AUTHORITY: { label: "Lãnh đạo phường", color: "gold" },
  SYSTEM_ADMIN: { label: "Quản trị kỹ thuật", color: "red" },
  UNIT_HEAD: { label: "Trưởng đơn vị", color: "blue" },
  UNIT_DEPUTY: { label: "Phó trưởng đơn vị", color: "cyan" },
  SPECIALIST: { label: "Chuyên môn", color: "geekblue" },
  OUT_OF_SCOPE: { label: "Chưa áp dụng KPI", color: "default" },
};

/** Hiển thị khung ứng dụng và điều hướng cho tài khoản đã đăng nhập. */
export default function AppLayout() {
  const navigate = useNavigate();
  const location = useLocation();
  const { user, logout, isAdmin } = useAuth();
  const evaluationData = useEvaluationData();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [isChangePasswordOpen, setIsChangePasswordOpen] = useState(false);
  const [pwdLoading, setPwdLoading] = useState(false);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [pwdForm] = Form.useForm();
  const screens = Grid.useBreakpoint();
  const isMobile = !screens.md;

  const now = new Date();
  const userId = user?.user_id;
  const levelInfo = ORGANIZATION_ROLE_TAG[
    user?.is_admin ? "ADMIN" : user?.organization_role
  ] || {
    label: "Cán bộ",
    color: "default",
  };

  /** Đăng xuất và chuyển người dùng về trang đăng nhập. */
  const handleLogout = () => {
    logout();
    navigate("/login", { replace: true });
  };

  /** Chuyển đến mục được chọn và đóng menu trên thiết bị di động. */
  const handleMenuClick = ({ key }) => {
    navigate(key);
    setMobileMenuOpen(false);
  };

  /** Xử lý đổi mật khẩu của tài khoản đang đăng nhập. */
  const handleChangePassword = async (values) => {
    setPwdLoading(true);
    try {
      await authApi.changePassword(values.oldPassword, values.newPassword);
      message.success("Đổi mật khẩu thành công!");
      setIsChangePasswordOpen(false);
      pwdForm.resetFields();
    } catch (error) {
      message.error(
        error.response?.data?.detail ||
          "Không thể đổi mật khẩu, vui lòng kiểm tra lại!",
      );
    } finally {
      setPwdLoading(false);
    }
  };

  const menuItems = [
    { key: "/dashboard", icon: <BarChartOutlined />, label: "Tổng quan" },
    ...(["UBND_AUTHORITY", "UNIT_HEAD", "UNIT_DEPUTY"].includes(
      user?.organization_role,
    ) || isAdmin
      ? [{ key: "/heatmap", icon: <HeatMapOutlined />, label: "Sơ đồ" }]
      : []),
    { key: `/employees/${userId}`, icon: <TeamOutlined />, label: "Hồ sơ" },
    { key: "/tasks", icon: <ProjectOutlined />, label: "Công việc" },
    { key: "/evidences", icon: <FileSearchOutlined />, label: "Minh chứng" },
    {
      key: `/kpi/${userId}`,
      icon: <FileDoneOutlined />,
      label: "Đánh giá",
      onMouseEnter: () => {
        const month = currentEvaluationMonth();
        if (!evaluationData.get(userId, month))
          evaluationData.refresh(userId, month).catch(() => {});
      },
    },
    { key: "/copilot", icon: <RobotOutlined />, label: "Trợ lý" },
    { key: "/reports", icon: <ProfileOutlined />, label: "Báo cáo" },
    ...(isAdmin
      ? [
          {
            key: "/admin",
            icon: <SettingOutlined />,
            label: "Quản trị",
          },
        ]
      : []),
  ];

  const selectedMenuKey = location.pathname.startsWith("/employees/")
    ? `/employees/${userId}`
    : location.pathname.startsWith("/kpi/")
      ? `/kpi/${userId}`
      : location.pathname.startsWith("/evidences/")
        ? "/evidences"
        : location.pathname;

  return (
    <Layout className="app-shell">
      {!isMobile && (
        <Sider
          width={232}
          collapsedWidth={72}
          collapsed={collapsed}
          className={`app-sidebar ${collapsed ? "app-sidebar--collapsed" : ""}`}
        >
          <div
            className={`sidebar-brand ${collapsed ? "sidebar-brand--collapsed" : ""}`}
          >
            <span className="sidebar-brand__seal">
              <BrandMark title="Biểu trưng Gia Viên" />
            </span>
            <span className="sidebar-brand__copy" aria-hidden={collapsed}>
              <strong>UBND PHƯỜNG GIA VIÊN</strong>
              <small>KPI Copilot · Gia Viên</small>
            </span>
          </div>
          <Menu
            theme="dark"
            mode="inline"
            selectedKeys={[selectedMenuKey]}
            items={menuItems}
            onClick={handleMenuClick}
            inlineCollapsed={collapsed}
          />
          <div className="sidebar-footer">
            <div
              className={`sidebar-account ${collapsed ? "sidebar-account--collapsed" : ""}`}
            >
              <Avatar
                size={34}
                src={user?.avatar_url}
                icon={<UserOutlined />}
                className="sidebar-account__avatar"
              />
              <span className="sidebar-account__copy" aria-hidden={collapsed}>
                <strong>{user?.full_name}</strong>
                <small>{levelInfo.label}</small>
              </span>
            </div>
            <Tooltip
              title={collapsed ? "Mở rộng menu" : "Thu gọn menu"}
              placement="right"
            >
              <button
                className="sidebar-collapse-btn"
                onClick={() => setCollapsed((value) => !value)}
                type="button"
                aria-label={collapsed ? "Mở rộng menu" : "Thu gọn menu"}
              >
                {collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
                <span
                  className="sidebar-collapse-btn__text"
                  aria-hidden={collapsed}
                >
                  Thu gọn
                </span>
              </button>
            </Tooltip>
          </div>
        </Sider>
      )}

      <Drawer
        title={
          <div className="mobile-drawer-brand">
            <span className="mobile-drawer-brand__seal">
              <BrandMark title="Biểu trưng Gia Viên" />
            </span>
            <span>
              <strong>UBND PHƯỜNG GIA VIÊN</strong>
              <small>KPI Copilot · Gia Viên</small>
            </span>
          </div>
        }
        placement="left"
        width={280}
        open={mobileMenuOpen}
        onClose={() => setMobileMenuOpen(false)}
        className="mobile-navigation"
        styles={{ body: { padding: 0 } }}
      >
        <Menu
          theme="dark"
          mode="inline"
          selectedKeys={[selectedMenuKey]}
          items={menuItems}
          onClick={handleMenuClick}
        />
        <div className="mobile-navigation__account">
          <Avatar src={user?.avatar_url} icon={<UserOutlined />} />
          <span>
            <strong>{user?.full_name}</strong>
            <small>{levelInfo.label}</small>
          </span>
        </div>
      </Drawer>

      <Layout className="app-main">
        <Header className="app-header">
          <div className="app-header__left">
            <Button
              type="text"
              className="mobile-menu-trigger"
              icon={
                isMobile || collapsed ? (
                  <MenuUnfoldOutlined />
                ) : (
                  <MenuFoldOutlined />
                )
              }
              onClick={() =>
                isMobile
                  ? setMobileMenuOpen(true)
                  : setCollapsed((value) => !value)
              }
              aria-label={isMobile ? "Mở menu điều hướng" : "Thu gọn menu"}
            />
          </div>
          <div className="app-header__right">
            <HeaderInternalChat />
            <div className="app-header__datetime">
              <CalendarOutlined />
              <span>{WEEKDAYS[now.getDay()]},</span>
              <strong>
                {String(now.getDate()).padStart(2, "0")}/
                {String(now.getMonth() + 1).padStart(2, "0")}/
                {now.getFullYear()}
              </strong>
            </div>
            <Popover
              trigger="click"
              placement="bottomRight"
              open={notificationsOpen}
              onOpenChange={setNotificationsOpen}
              overlayClassName="notification-popover"
              title={
                <span className="notification-popover__title">Thông báo</span>
              }
              content={
                <div className="notification-empty">
                  <Empty
                    image={Empty.PRESENTED_IMAGE_SIMPLE}
                    description={false}
                  />
                  <strong>Bạn đã cập nhật mọi thứ</strong>
                  <span>Hiện chưa có thông báo mới.</span>
                </div>
              }
            >
              <Tooltip
                title="Thông báo"
                open={notificationsOpen ? false : undefined}
              >
                <Button
                  type="text"
                  className={`header-icon-button ${notificationsOpen ? "header-icon-button--active" : ""}`}
                  icon={<BellOutlined />}
                  aria-label="Thông báo"
                  aria-haspopup="dialog"
                  aria-expanded={notificationsOpen}
                />
              </Tooltip>
            </Popover>
            <div className="header-user-info">
              <Avatar
                size={32}
                src={user?.avatar_url}
                icon={<UserOutlined />}
              />
              <div className="header-user-info__text">
                <span className="header-user-info__name">
                  {user?.full_name}
                </span>
                <span className="header-user-info__role">
                  {levelInfo.label}
                </span>
              </div>
              <Tooltip title="Đổi mật khẩu">
                <Button
                  id="change-pwd-btn"
                  type="text"
                  icon={<LockOutlined />}
                  onClick={() => setIsChangePasswordOpen(true)}
                />
              </Tooltip>
              <Tooltip title="Đăng xuất">
                <Button
                  id="logout-btn"
                  type="text"
                  danger
                  icon={<LogoutOutlined />}
                  onClick={handleLogout}
                />
              </Tooltip>
            </div>
          </div>
        </Header>
        <Content className="app-content">
          <Outlet />
        </Content>
      </Layout>

      <Modal
        title="Đổi mật khẩu"
        open={isChangePasswordOpen}
        onCancel={() => {
          setIsChangePasswordOpen(false);
          pwdForm.resetFields();
        }}
        footer={null}
        destroyOnHidden
      >
        <Form form={pwdForm} layout="vertical" onFinish={handleChangePassword}>
          <Form.Item
            name="oldPassword"
            label="Mật khẩu cũ"
            rules={[{ required: true, message: "Vui lòng nhập mật khẩu cũ" }]}
          >
            <Input.Password placeholder="Nhập mật khẩu cũ" />
          </Form.Item>
          <Form.Item
            name="newPassword"
            label="Mật khẩu mới"
            rules={[
              { required: true, message: "Vui lòng nhập mật khẩu mới" },
              { min: 8, message: "Mật khẩu mới phải từ 8 ký tự trở lên" },
            ]}
          >
            <Input.Password placeholder="Nhập mật khẩu mới" />
          </Form.Item>
          <Form.Item
            name="confirmPassword"
            label="Xác nhận mật khẩu mới"
            dependencies={["newPassword"]}
            rules={[
              { required: true, message: "Vui lòng xác nhận mật khẩu mới" },
              ({ getFieldValue }) => ({
                validator(_, value) {
                  if (!value || getFieldValue("newPassword") === value) {
                    return Promise.resolve();
                  }
                  return Promise.reject(
                    new Error("Mật khẩu xác nhận không khớp!"),
                  );
                },
              }),
            ]}
          >
            <Input.Password placeholder="Xác nhận mật khẩu mới" />
          </Form.Item>
          <div className="modal-actions">
            <Button
              onClick={() => {
                setIsChangePasswordOpen(false);
                pwdForm.resetFields();
              }}
            >
              Hủy
            </Button>
            <Button type="primary" htmlType="submit" loading={pwdLoading}>
              Cập nhật
            </Button>
          </div>
        </Form>
      </Modal>
      <FloatingCopilot />
    </Layout>
  );
}
