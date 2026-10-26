export const statusLabel = {
  VERIFIED: "Đã xác minh",
  SUBMITTED: "Chờ xác minh",
  COMPLETED: "Hoàn thành",
  IN_PROGRESS: "Đang thực hiện",
  OVERDUE: "Quá hạn",
  NOT_STARTED: "Chưa bắt đầu",
  UPLOADED: "Đã upload",
  PROCESSING: "Đang xử lý",
  ANALYZED: "Đã phân tích",
  FAILED: "Lỗi",
};

export const roleLabel = {
  admin: "Quản trị viên",
  user: "Người dùng",
};

export const kpiTemplateLabel = {
  ADMIN: "Quản trị hệ thống",
  LANH_DAO_XA: "Lãnh đạo UBND phường",
  LANH_DAO_DON_VI: "Trưởng đơn vị",
  NGUYEN_HUU_TUNG_TRUONG_PHONG_KINH_TE:
    "Nguyễn Hữu Tùng - Trưởng phòng Kinh tế",
  PHO_LANH_DAO_DON_VI: "Phó trưởng đơn vị",
  CHUYEN_MON_NGHIEP_VU: "Công chức chuyên môn, nghiệp vụ",
  CHUA_THUOC_PHAM_VI_KPI: "Viên chức chưa thuộc phạm vi KPI",
};

export const organizationRoleLabel = {
  LEADERSHIP: "Lãnh đạo UBND phường",
  UBND_AUTHORITY: "Lãnh đạo UBND phường",
  UNIT_HEAD: "Trưởng đơn vị",
  UNIT_DEPUTY: "Phó trưởng đơn vị",
  SPECIALIST: "Công chức chuyên môn, nghiệp vụ",
  OUT_OF_SCOPE: "Chưa thuộc phạm vi KPI",
};

export const riskLevelLabel = {
  LOW: "Thấp",
  MEDIUM: "Trung bình",
  HIGH: "Cao",
};

/** Ánh xạ điểm KPI sang màu cảnh báo tương ứng. */
export const riskColor = (score) => {
  if (score >= 85) return "#22c55e";
  if (score >= 70) return "#f59e0b";
  return "#ef4444";
};

/** Định dạng ngày tùy chọn theo cách hiển thị tiếng Việt. */
export const formatDate = (value) =>
  value ? new Date(value).toLocaleDateString("vi-VN") : "-";

/** Chuẩn hóa điểm phù hợp có thể được lưu theo thang 0-1 hoặc 0-100. */
export const normalizePercentScore = (value) => {
  const numericValue = Number(value);
  if (!Number.isFinite(numericValue)) return 0;
  const percent = numericValue >= 0 && numericValue <= 1
    ? numericValue * 100
    : numericValue;
  return Math.round(Math.min(100, Math.max(0, percent)));
};
