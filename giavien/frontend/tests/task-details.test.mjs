import assert from "node:assert/strict";
import test from "node:test";
import {
  progressValue,
  taskPermissions,
  taskProgress,
  taskStatusOptions,
} from "../src/utils/taskDetails.js";

test("progress comes from assignments, never from overdue or in-progress status", () => {
  assert.equal(
    taskProgress({
      status: "OVERDUE",
      assignees: [{ progress_percent: 20 }, { progress_percent: 60 }],
    }),
    40,
  );
  assert.equal(taskProgress({ status: "IN_PROGRESS", assignees: [] }), null);
  assert.equal(
    taskProgress({
      assignees: [{ progress_percent: null }, { progress_percent: 100 }],
    }),
    null,
  );
  assert.equal(taskProgress({ assignees: [{ progress_percent: 0 }] }), 0);
  assert.equal(progressValue(""), null);
  assert.equal(progressValue("invalid"), null);
});

test("only the creator can edit; participants only update their own unlocked assignment", () => {
  const task = {
    creator_id: 7,
    status: "IN_PROGRESS",
    assignees: [
      { user_id: 53, status: "VERIFIED" },
      { user_id: 54, status: "IN_PROGRESS" },
    ],
  };
  assert.equal(taskPermissions(task, 7).canEdit, true);
  assert.equal(taskPermissions(task, 7).canUpdate, false);
  assert.equal(taskPermissions(task, 53).canUpdate, false);
  assert.equal(taskPermissions(task, "54").canUpdate, true);
  assert.equal(taskPermissions(task, 54).canEdit, false);
  assert.equal(taskPermissions(task).canUpdate, false);
  assert.equal(
    taskPermissions({ ...task, status: "VERIFIED" }, 7).canEdit,
    false,
  );
});

test("manual status choices never include verification or computed overdue", () => {
  assert.deepEqual(
    taskStatusOptions.map((item) => item.value),
    ["NOT_STARTED", "IN_PROGRESS", "SUBMITTED"],
  );
});
