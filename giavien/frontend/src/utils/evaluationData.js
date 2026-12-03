// A bounded, in-memory snapshot per target and period, owned by the signed-in provider.
export function createEvaluationStore(fetchEvaluation) {
  const snapshots = new Map();
  const pending = new Map();
  const keyFor = (userId, month) => `${userId}:${month}`;
  const get = (userId, month) => snapshots.get(keyFor(userId, month))?.data;
  const remember = (userId, month, data) => {
    const key = keyFor(userId, month);
    snapshots.delete(key);
    snapshots.set(key, { data, at: Date.now() });
    if (snapshots.size > 20) snapshots.delete(snapshots.keys().next().value);
  };
  const invalidate = (userId, month) => {
    const key = keyFor(userId, month);
    snapshots.delete(key);
    pending.delete(key);
  };
  const refresh = (userId, month, { reuseRecent = false } = {}) => {
    const key = keyFor(userId, month);
    if (pending.has(key)) return pending.get(key);
    const snapshot = snapshots.get(key);
    // Reuse a just-finished hover prefetch; revisits still refresh from the API.
    if (reuseRecent && snapshot && Date.now() - snapshot.at < 1000)
      return Promise.resolve(snapshot.data);
    const promise = Promise.resolve()
      .then(() => fetchEvaluation(userId, month))
      .then((data) => {
        if (pending.get(key) === promise) remember(userId, month, data);
        return data;
      })
      .catch((error) => {
        if (
          [401, 403, 404].includes(error.response?.status) &&
          pending.get(key) === promise
        )
          snapshots.delete(key);
        throw error;
      })
      .finally(() => {
        if (pending.get(key) === promise) pending.delete(key);
      });
    pending.set(key, promise);
    return promise;
  };
  return { get, remember, invalidate, refresh };
}

export function currentEvaluationMonth() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
}
