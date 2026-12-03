const TASK_STATES = [
  { key: "VERIFIED", name: "Hoàn thành", color: "#15966a" },
  { key: "IN_PROGRESS", name: "Đang thực hiện", color: "#4783db" },
  { key: "SUBMITTED", name: "Chờ xác minh", color: "#dda128" },
  { key: "NOT_STARTED", name: "Chưa bắt đầu", color: "#a0aec0" },
  { key: "OVERDUE", name: "Quá hạn", color: "#d74a51" },
];

const count = (value) => {
  const number = Number(value);
  return Number.isFinite(number) ? Math.max(0, number) : 0;
};

export function taskDistribution(data = {}) {
  const source = data ?? {};
  const rows = TASK_STATES.map((state) => ({
    ...state,
    value:
      count(source[state.key]) +
      (state.key === "VERIFIED" ? count(source.COMPLETED) : 0),
  }));
  for (const [key, value] of Object.entries(source)) {
    if (
      key !== "COMPLETED" &&
      !TASK_STATES.some((state) => state.key === key)
    ) {
      rows.push({ key, name: key, color: "#8a94a5", value: count(value) });
    }
  }
  const total = rows.reduce((sum, row) => sum + row.value, 0);
  return {
    rows: rows.map((row) => ({
      ...row,
      percent: total ? (row.value / total) * 100 : 0,
    })),
    total,
    completed: rows[0].value,
    completionRate: total ? (rows[0].value / total) * 100 : 0,
  };
}

// The API returns `score`; older callers supply `value`. Missing scores must
// stay missing rather than silently becoming zero or fabricating a trend.
export function kpiTrend(data = []) {
  return (Array.isArray(data) ? data : []).flatMap((row) => {
    const raw = row.score ?? row.value;
    if (raw == null || raw === "" || !Number.isFinite(Number(raw))) return [];
    const month = String(row.month ?? "");
    const match = /^(\d{4})-(0[1-9]|1[0-2])$/.exec(month);
    return [
      {
        month,
        label: match ? `T${Number(match[2])}` : month,
        period: match ? `${match[2]}/${match[1]}` : month,
        value: Number(raw),
      },
    ];
  });
}
