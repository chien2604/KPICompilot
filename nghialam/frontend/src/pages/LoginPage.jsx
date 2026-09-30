import { useState } from "react";
import { useNavigate, useLocation } from "react-router-dom";
import { Alert, Button, Form, Input, Spin, Modal, message } from "antd";
import {
  ArrowRightOutlined,
  CheckCircleFilled,
  LockOutlined,
  MailOutlined,
  SafetyCertificateOutlined,
} from "@ant-design/icons";
import { useAuth } from "../contexts/AuthContext";
import { authApi } from "../api/authApi";
import BrandMark from "../components/BrandMark";

/** Render the email and password login workflow. */
export default function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [form] = Form.useForm();
  const [pwdForm] = Form.useForm();
  const [loading, setLoading] = useState(false);
  const [pwdLoading, setPwdLoading] = useState(false);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [error, setError] = useState(null);

  const from = location.state?.from?.pathname || "/dashboard";

  /** Authenticate an active account and navigate to the requested page. */
  const handleSubmit = async (values) => {
    setError(null);
    setLoading(true);
    try {
      await login(values.email, values.password);
      navigate(from, { replace: true });
    } catch (err) {
      setError(
        err.response?.data?.detail ||
          "Đăng nhập thất bại. Vui lòng kiểm tra lại.",
      );
    } finally {
      setLoading(false);
    }
  };

  /** Change the password after validating the current public credentials. */
  const handlePublicChangePassword = async (values) => {
    setPwdLoading(true);
    try {
      await authApi.changePasswordPublic(
        values.email,
        values.oldPassword,
        values.newPassword,
      );
      message.success(
        "Đổi mật khẩu thành công! Hãy đăng nhập lại bằng mật khẩu mới.",
      );
      setIsModalOpen(false);
      pwdForm.resetFields();
    } catch (err) {
      message.error(
        err.response?.data?.detail ||
          "Đổi mật khẩu thất bại. Vui lòng kiểm tra lại thông tin.",
      );
    } finally {
      setPwdLoading(false);
    }
  };

  return (
    <div className="login-page">
      <div className="login-ambient" aria-hidden="true">
        <span className="login-ambient__orb login-ambient__orb--one" />
        <span className="login-ambient__orb login-ambient__orb--two" />
        <span className="login-ambient__grid" />
      </div>

      <main className="login-shell">
        <section className="login-story" aria-label="Giới thiệu hệ thống">
          <div className="login-story__brand">
            <span className="login-story__mark">
              <BrandMark title="Biểu trưng AI KPI Copilot Nghĩa Lâm" />
            </span>
            <span>
              <strong>UBND XÃ NGHĨA LÂM</strong>
              <small>Tỉnh Nghệ An</small>
            </span>
          </div>
          <div className="login-story__content">
            <span className="login-story__eyebrow">Nền tảng điều hành số</span>
            <h2>
              Quản trị công việc.
              <br />
              Đánh giá minh bạch.
            </h2>
            <p>
              Một không gian làm việc thống nhất cho nhiệm vụ, minh chứng và
              đánh giá KPI của cán bộ, công chức.
            </p>
            <div className="login-story__features">
              <span>
                <CheckCircleFilled /> Bảo mật theo vai trò
              </span>
              <span>
                <CheckCircleFilled /> Dữ liệu tập trung
              </span>
              <span>
                <CheckCircleFilled /> Hỗ trợ bởi AI
              </span>
            </div>
          </div>
          <p className="login-story__footer">AI KPI Copilot · Nghĩa Lâm</p>
        </section>

        <section className="login-card" aria-labelledby="login-heading">
          <div className="login-card__mobile-brand">
            <BrandMark title="Biểu trưng AI KPI Copilot Nghĩa Lâm" />
          </div>
          <span className="login-agency">CỔNG ĐĂNG NHẬP CÁN BỘ</span>
          <h1 id="login-heading" className="login-title">
            Chào mừng trở lại
          </h1>
          <p className="login-subtitle">
            Đăng nhập bằng tài khoản công vụ để tiếp tục công việc.
          </p>

          <div className="login-secure-note">
            <SafetyCertificateOutlined />
            <span>Phiên đăng nhập được bảo vệ an toàn</span>
          </div>

          <Form
            id="login-form"
            form={form}
            layout="vertical"
            onFinish={handleSubmit}
            requiredMark={false}
          >
            <Form.Item
              name="email"
              label="Email công vụ"
              rules={[
                { required: true, message: "Vui lòng nhập email" },
                { type: "email", message: "Email không hợp lệ" },
              ]}
            >
              <Input
                id="login-email"
                prefix={<MailOutlined />}
                placeholder="tenban@nghialam.gov.vn"
                size="large"
                autoComplete="email"
              />
            </Form.Item>

            <Form.Item
              name="password"
              label="Mật khẩu"
              rules={[{ required: true, message: "Vui lòng nhập mật khẩu" }]}
            >
              <Input.Password
                id="login-password"
                prefix={<LockOutlined />}
                placeholder="Nhập mật khẩu"
                size="large"
                autoComplete="current-password"
              />
            </Form.Item>

            {error && (
              <Form.Item className="login-error">
                <Alert type="error" message={error} showIcon />
              </Form.Item>
            )}

            <Form.Item className="login-submit-row">
              <Button
                id="login-submit"
                type="primary"
                htmlType="submit"
                size="large"
                block
                loading={loading}
                icon={loading ? <Spin size="small" /> : null}
              >
                <span>Đăng nhập</span>
                {!loading && <ArrowRightOutlined />}
              </Button>
            </Form.Item>

            <div className="login-help">
              <span>Bạn gặp vấn đề với mật khẩu?</span>
              <Button type="link" onClick={() => setIsModalOpen(true)}>
                Đổi mật khẩu
              </Button>
            </div>
          </Form>
        </section>
      </main>

      <Modal
        title={
          <span style={{ color: "#0f172a", fontWeight: 700 }}>
            Đổi mật khẩu tài khoản
          </span>
        }
        open={isModalOpen}
        onCancel={() => {
          setIsModalOpen(false);
          pwdForm.resetFields();
        }}
        footer={null}
        destroyOnHidden
      >
        <Form
          form={pwdForm}
          layout="vertical"
          onFinish={handlePublicChangePassword}
        >
          <Form.Item
            name="email"
            label="Email công vụ"
            rules={[
              { required: true, message: "Vui lòng nhập email" },
              { type: "email", message: "Email không hợp lệ" },
            ]}
          >
            <Input placeholder="Ví dụ: canbo@nghialam.gov.vn" />
          </Form.Item>

          <Form.Item
            name="oldPassword"
            label="Mật khẩu hiện tại"
            rules={[
              { required: true, message: "Vui lòng nhập mật khẩu hiện tại" },
            ]}
          >
            <Input.Password placeholder="Mật khẩu hiện tại của bạn" />
          </Form.Item>

          <Form.Item
            name="newPassword"
            label="Mật khẩu mới"
            rules={[
              { required: true, message: "Vui lòng nhập mật khẩu mới" },
              { min: 8, message: "Mật khẩu mới phải từ 8 ký tự trở lên" },
            ]}
          >
            <Input.Password placeholder="Mật khẩu mới muốn thay đổi" />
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
            <Input.Password placeholder="Nhập lại mật khẩu mới" />
          </Form.Item>

          <div
            style={{
              display: "flex",
              justifyContent: "flex-end",
              gap: 8,
              marginTop: 24,
            }}
          >
            <Button
              onClick={() => {
                setIsModalOpen(false);
                pwdForm.resetFields();
              }}
            >
              Hủy
            </Button>
            <Button type="primary" htmlType="submit" loading={pwdLoading}>
              Đổi mật khẩu
            </Button>
          </div>
        </Form>
      </Modal>
    </div>
  );
}
