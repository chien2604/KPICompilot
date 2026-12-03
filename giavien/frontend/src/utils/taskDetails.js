export const taskStatusOptions = [
  { value: "NOT_STARTED", label: "Chưa bắt đầu" },
  { value: "IN_PROGRESS", label: "Đang thực hiện" },
  { value: "SUBMITTED", label: "Chờ xác minh" },
];

export function progressValue(value) {
  if (value == null || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) ? Math.min(100, Math.max(0, number)) : null;
}

export function taskProgress(task) {
  const values = (task.assignees || []).map((item) =>
    progressValue(item.progress_percent),
  );
  if (!values.length || values.some((value) => value == null)) return null;
  return Math.round(
    values.reduce((sum, value) => sum + value, 0) / values.length,
  );
}

export function taskPermissions(task, currentUserId) {
  const mine =
    currentUserId == null
      ? null
      : task.assignees?.find(
          (item) => String(item.user_id) === String(currentUserId),
        );
  return {
    mine,
    canUpdate: Boolean(
      mine && mine.status !== "VERIFIED" && task.status !== "VERIFIED",
    ),
    canEdit:
      currentUserId != null &&
      String(task.creator_id) === String(currentUserId) &&
      task.status !== "VERIFIED",
  };
}

// API timestamps without an offset are stored as UTC; show local date and time.
export function taskDateTime(value) {
  if (!value) return "Chưa cập nhật";
  const source = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(value)
    ? `${value}Z`
    : value;
  const date = new Date(source);
  return Number.isNaN(date.getTime())
    ? "Chưa cập nhật"
    : date.toLocaleString("vi-VN", {
        hour: "2-digit",
        minute: "2-digit",
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
      });
}
