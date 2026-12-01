import type {
  AlertPreferences,
  CopilotChatResponse,
  CopilotMessage,
  CopilotStatus,
  Forecast,
  ForecastExplanation,
  HistoryPoint,
  ModelMetadata,
  ScenarioLogEntry,
  ShapForecastExplanation,
  SystemMonitoring,
  TrafficAlertResponse,
  TrafficAnomaly,
  TrafficPatternPoint,
  TrafficSummaryResponse,
  User,
  WeatherScenario,
  WeatherScenarioInput,
} from "./types";
const API_BASE = import.meta.env.VITE_API_URL ?? "";
export async function request<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      credentials: "include",
      ...init,
    });
  } catch {
    throw new Error(
      "Cannot reach FlowCast. Check that the local API is running, then try again.",
    );
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const d = body?.detail;
    throw new Error(
      typeof d === "string"
        ? d
        : Array.isArray(d)
          ? d.map((i: { msg: string }) => i.msg).join(". ")
          : "The request could not be completed. Please try again.",
    );
  }
  return response.json() as Promise<T>;
}
export async function loadDashboard(horizon = 1) {
  const query = `?horizon=${horizon}`;
  const [forecast, history, model] = await Promise.all([
    request<Forecast>(`/api/v1/forecast/latest${query}`),
    request<HistoryPoint[]>(`/api/v1/history?limit=72&horizon=${horizon}`),
    request<ModelMetadata>(`/api/v1/model${query}`),
  ]);
  return { forecast, history, model };
}
export const getSession = () =>
  request<{ user: User | null }>("/api/v1/auth/me");
export const signOut = () => request("/api/v1/auth/logout", { method: "POST" });
export const authenticate = (
  mode: "login" | "register",
  values: { name?: string; email: string; password: string },
) =>
  request<{ user: User }>(`/api/v1/auth/${mode}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(values),
  });
export const runWeatherScenario = (overrides: WeatherScenarioInput) =>
  request<WeatherScenario>("/api/v1/scenarios/weather", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(overrides),
  });
export const loadRecentScenarios = (limit = 10) =>
  request<ScenarioLogEntry[]>(`/api/v1/scenarios/recent?limit=${limit}`);
export const renameScenario = (id: number, name: string) =>
  request<{ id: number; name: string }>(`/api/v1/scenarios/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
export const deleteScenario = (id: number) =>
  request<{ deleted: number }>(`/api/v1/scenarios/${id}`, {
    method: "DELETE",
  });
export const explainForecast = (horizon: number) =>
  request<ForecastExplanation>(`/api/v1/forecast/explain?horizon=${horizon}`);
export const explainForecastShap = (horizon: number) =>
  request<ShapForecastExplanation>(
    `/api/v1/forecast/explain/shap?horizon=${horizon}`,
  );
export const loadTrafficPattern = () =>
  request<TrafficPatternPoint[]>("/api/v1/intelligence/hourly-pattern");
export const loadTrafficSummary = () =>
  request<TrafficSummaryResponse>("/api/v1/intelligence/summary");
export const loadTrafficAnomalies = (horizon = 1, limit = 48) =>
  request<TrafficAnomaly[]>(
    `/api/v1/intelligence/anomalies?horizon=${horizon}&limit=${limit}`,
  );
export const loadTrafficAlerts = (
  horizon = 1,
  thresholds?: { volume?: number; width?: number },
) => {
  const params = new URLSearchParams({ horizon: String(horizon) });
  if (thresholds?.volume !== undefined)
    params.set("volume_threshold", String(thresholds.volume));
  if (thresholds?.width !== undefined)
    params.set("uncertainty_width_threshold", String(thresholds.width));
  return request<TrafficAlertResponse>(
    `/api/v1/intelligence/alerts?${params.toString()}`,
  );
};
export const loadAlertPreferences = () =>
  request<AlertPreferences>("/api/v1/intelligence/alerts/preferences");
export const saveAlertPreferences = (prefs: {
  volume_threshold: number;
  uncertainty_width_threshold: number;
}) =>
  request<AlertPreferences>("/api/v1/intelligence/alerts/preferences", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(prefs),
  });
export const acknowledgeAlerts = (alertIds: string[]) =>
  request<AlertPreferences>("/api/v1/intelligence/alerts/acknowledge", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ alert_ids: alertIds }),
  });
export const loadSystemMonitoring = (horizon = 1) =>
  request<SystemMonitoring>(`/api/v1/system/monitoring?horizon=${horizon}`);
export const getCopilotStatus = () =>
  request<CopilotStatus>("/api/v1/copilot/status");
export const getCopilotHistory = () =>
  request<CopilotMessage[]>("/api/v1/copilot/history");
export const clearCopilotHistory = () =>
  request<{ status: string }>("/api/v1/copilot/history", {
    method: "DELETE",
  });
export const sendCopilotQuestion = (question: string, horizon = 1) =>
  request<CopilotChatResponse>("/api/v1/copilot/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, horizon }),
  });
