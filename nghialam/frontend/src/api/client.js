import axios from "axios";

export const apiClient = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || "/api",
  timeout: 120000,
});

// Attach the current access token to every API request.
apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem("kpi_access_token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Chỉ chuyển trang khi phiên được bảo vệ hết hạn; lỗi đăng nhập được hiển thị tại biểu mẫu.
apiClient.interceptors.response.use(
  (res) => res,
  (err) => {
    const isLoginRequest = err.config?.url === "/auth/login";
    if (err.response?.status === 401 && !isLoginRequest) {
      localStorage.removeItem("kpi_access_token");
      localStorage.removeItem("kpi_user");
      window.location.href = "/login";
    }
    return Promise.reject(err);
  },
);
