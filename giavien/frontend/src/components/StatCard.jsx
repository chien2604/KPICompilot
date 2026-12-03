import { Card } from "antd";

/** Kết xuất thành phần giao diện và xử lý dữ liệu liên quan. */
export default function StatCard({
  title,
  value,
  suffix,
  precision,
  icon,
  subtext,
  tone = "blue",
  progress,
}) {
  const displayValue =
    value == null
      ? "—"
      : precision != null
        ? Number(value).toFixed(precision)
        : value;
  const progressValue =
    progress == null ? null : Math.min(100, Math.max(0, progress));

  return (
    <Card className={`stat-card stat-card--${tone}`}>
      <div className="stat-card__icon">{icon}</div>
      <div className="stat-card__body">
        <div className="stat-card__title">{title}</div>
        <div className="stat-card__value-row">
          <span className="stat-card__value">{displayValue}</span>
          {suffix && <span className="stat-card__suffix">{suffix}</span>}
        </div>
        {subtext && <div className="stat-card__subtext">{subtext}</div>}
        {progressValue != null && (
          <div
            className="stat-card__progress"
            role="progressbar"
            aria-label={title}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={progressValue}
          >
            <span style={{ width: `${progressValue}%` }} />
          </div>
        )}
      </div>
    </Card>
  );
}
