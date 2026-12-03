import assert from "node:assert/strict";
import test from "node:test";
import { createEvaluationStore } from "../src/utils/evaluationData.js";

test("evaluation prefetch and navigation share a request, while revisits fetch fresh data", async () => {
  let calls = 0;
  const store = createEvaluationStore(async () => ({ score: ++calls }));
  const prefetched = store.refresh(2, "2026-10");
  assert.equal(store.refresh(2, "2026-10"), prefetched);
  await prefetched;
  assert.equal(store.get(2, "2026-10").score, 1);
  await store.refresh(2, "2026-10", { reuseRecent: true });
  assert.equal(calls, 1);
  await store.refresh(2, "2026-10");
  assert.equal(store.get(2, "2026-10").score, 2);
});

test("target, period and account stores are isolated; errors never turn into zero scores", async () => {
  let error;
  const store = createEvaluationStore(async (id, month) => {
    if (error) throw error;
    return { id, month, score: null };
  });
  await store.refresh(2, "2026-10");
  assert.equal(store.get(3, "2026-10"), undefined);
  assert.equal(store.get(2, "2026-11"), undefined);
  assert.equal(createEvaluationStore(() => {}).get(2, "2026-10"), undefined);
  error = { response: { status: 503 } };
  await assert.rejects(store.refresh(2, "2026-10"));
  assert.equal(store.get(2, "2026-10").score, null);
  error = { response: { status: 403 } };
  await assert.rejects(store.refresh(2, "2026-10"));
  assert.equal(store.get(2, "2026-10"), undefined);
});

test("an invalidated in-flight read cannot overwrite a newly saved result", async () => {
  let resolve;
  const store = createEvaluationStore(
    () =>
      new Promise((done) => {
        resolve = done;
      }),
  );
  const oldRead = store.refresh(2, "2026-10");
  await Promise.resolve();
  store.invalidate(2, "2026-10");
  store.remember(2, "2026-10", { score: 92, score_status: "CONFIRMED" });
  resolve({ score: 80 });
  await oldRead;
  assert.equal(store.get(2, "2026-10").score, 92);
});
