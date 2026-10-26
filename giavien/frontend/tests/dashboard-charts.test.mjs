import assert from "node:assert/strict";
import test from "node:test";
import { taskDistribution, kpiTrend } from "../src/utils/dashboardCharts.js";

test("actual task statuses retain counts and only verified work counts as complete", () => {
  const result = taskDistribution({
    VERIFIED: 60,
    IN_PROGRESS: 10,
    SUBMITTED: 10,
    NOT_STARTED: 10,
    OVERDUE: 10,
  });
  assert.equal(result.total, 100);
  assert.equal(result.completed, 60);
  assert.equal(result.completionRate, 60);
  assert.equal(
    result.rows.find((row) => row.key === "SUBMITTED").name,
    "Chờ xác minh",
  );
  assert.equal(
    result.rows.reduce((sum, row) => sum + row.percent, 0),
    100,
  );
});

test("legacy completion counts and empty task data produce finite percentages", () => {
  assert.equal(
    taskDistribution({ COMPLETED: 4, IN_PROGRESS: 1 }).completionRate,
    80,
  );
  const empty = taskDistribution(null);
  assert.equal(empty.total, 0);
  assert.ok(empty.rows.every((row) => row.percent === 0));
});

test("API scores, zero and a single period remain visible without invented history", () => {
  assert.deepEqual(kpiTrend([{ month: "2026-10", score: 0 }]), [
    { month: "2026-10", label: "T10", period: "10/2026", value: 0 },
  ]);
  assert.equal(kpiTrend([{ month: "T1", value: 24.6 }])[0].value, 24.6);
  assert.equal(
    kpiTrend([{ month: "2026-10", score: 70.7, value: 99 }])[0].value,
    70.7,
  );
  assert.deepEqual(
    kpiTrend([
      { month: "2026-09", score: null },
      { month: "2026-10", score: "invalid" },
    ]),
    [],
  );
});
