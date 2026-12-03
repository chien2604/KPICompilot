import { createContext, useContext, useMemo } from "react";
import { kpiApi } from "../api/kpiApi";
import { useAuth } from "./AuthContext";
import { createEvaluationStore } from "../utils/evaluationData";

const EvaluationDataContext = createContext(null);

export function EvaluationDataProvider({ children }) {
  const { user } = useAuth();
  const store = useMemo(() => createEvaluationStore(kpiApi.evaluation), [user]);
  return (
    <EvaluationDataContext.Provider value={store}>
      {children}
    </EvaluationDataContext.Provider>
  );
}

export function useEvaluationData() {
  const store = useContext(EvaluationDataContext);
  if (!store) throw new Error("EvaluationDataProvider is required");
  return store;
}
