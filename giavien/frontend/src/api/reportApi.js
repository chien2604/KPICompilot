import { apiClient } from "./client";

export const reportApi = {
  list: () => apiClient.get("/reports").then((res) => res.data),

  // Sinh báo cáo có thể lâu hơn các API khác; sau timeout giao diện sẽ theo dõi
  // danh sách báo cáo cho đến khi backend lưu xong, không yêu cầu tải lại trang.
  generate: (payload) =>
    apiClient
      .post("/reports/generate", payload, { timeout: 300000 })
      .then((res) => res.data),

  update: (id, content) =>
    apiClient.patch(`/reports/${id}`, { content }).then((res) => res.data),
  remove: (id) => apiClient.delete(`/reports/${id}`).then((res) => res.data),
  get: (id) => apiClient.get(`/reports/${id}`).then((res) => res.data),

  exportDocx: (id) =>
    apiClient
      .get(`/reports/${id}/export/docx`, { responseType: "blob" })
      .then((res) => res.data),
};

/** Tải nội dung nhị phân về máy dưới dạng tệp. */
export function downloadBlob(blob, filename) {
  const url = window.URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(url);
}
