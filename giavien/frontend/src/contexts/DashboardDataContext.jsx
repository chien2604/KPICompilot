import {
  createContext,
  useCallback,
  useContext,
  useRef,
  useState,
} from "react";
import { kpiApi } from "../api/kpiApi";

const DashboardDataContext = createContext(null);

// This provider lives inside the protected layout: navigation keeps its data,
// while leaving the authenticated area discards the snapshot.
export function DashboardDataProvider({ children }) {
  const [data, setData] = useState(null);
  const [organization, setOrganization] = useState(null);
  const [refreshing, setRefreshing] = useState(false);
  const [organizationLoading, setOrganizationLoading] = useState(false);
  const [error, setError] = useState(false);
  const [organizationError, setOrganizationError] = useState(false);
  const dashboardRequest = useRef(null);
  const organizationRequest = useRef(null);

  const refreshOrganization = useCallback(() => {
    if (organizationRequest.current) return organizationRequest.current;
    setOrganizationLoading(true);
    setOrganizationError(false);
    organizationRequest.current = kpiApi
      .heatmap()
      .then((rows) => {
        // The compact organization panel only needs fields already returned
        // by heatmap; avoid three additional users/departments/ranking calls.
        setOrganization({
          data: rows,
          departments: rows.map((row) => ({
            id: row.department_id,
            name: row.department,
            unit_type: row.unit_type,
          })),
          users: rows.flatMap((row) => row.members ?? []),
        });
      })
      .catch(() => setOrganizationError(true))
      .finally(() => {
        setOrganizationLoading(false);
        organizationRequest.current = null;
      });
    return organizationRequest.current;
  }, []);

  const refresh = useCallback(() => {
    if (dashboardRequest.current) return dashboardRequest.current;
    setRefreshing(true);
    setError(false);
    dashboardRequest.current = kpiApi
      .dashboard()
      .then((dashboard) => {
        setData(dashboard);
        // Render the main figures immediately. A slow or failed organization
        // request must not block personal, department or organization charts.
        if (dashboard.scope === "organization") refreshOrganization();
      })
      .catch(() => setError(true))
      .finally(() => {
        setRefreshing(false);
        dashboardRequest.current = null;
      });
    return dashboardRequest.current;
  }, [refreshOrganization]);

  return (
    <DashboardDataContext.Provider
      value={{
        data,
        organization,
        refreshing,
        organizationLoading,
        error,
        organizationError,
        refresh,
        refreshOrganization,
      }}
    >
      {children}
    </DashboardDataContext.Provider>
  );
}

export function useDashboardData() {
  const context = useContext(DashboardDataContext);
  if (!context) throw new Error("DashboardDataProvider is required");
  return context;
}
