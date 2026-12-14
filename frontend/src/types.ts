export type Location = {
  id: string;
  name: string;
  region: string;
  latitude: number;
  longitude: number;
  coordinate_note?: string;
};

export type ForecastIdentity = {
  issue_time: string;
  target_time: string;
  horizon_hours: number;
  model_version: string;
};

export type Forecast = ForecastIdentity & {
  location: Location;
  predicted_volume: number;
  units: string;
  model_version: string;
  model_name: string;
  data_mode: string;
  source: string;
  prediction_intervals: Record<
    string,
    { level: number; lower: number; upper: number; median?: number }
  >;
};

export type HistoryPoint = ForecastIdentity & {
  timestamp: string;
  actual: number;
  predicted: number;
  absolute_error: number | null;
  prediction_intervals: Forecast["prediction_intervals"];
};

export type TrafficPatternPoint = {
  weekday: number;
  hour: number;
  mean_volume: number;
  observations: number;
};

export type TrafficPatternSummary = {
  observed_hours: number;
  mean_volume: number;
  median_volume: number;
  p90_volume: number;
  peak_hour: number;
  peak_hour_mean: number;
  quietest_hour: number;
  quietest_hour_mean: number;
  weekday_mean: number;
  weekend_mean: number;
  holiday_mean: number;
  non_holiday_mean: number;
};

export type TrafficSummaryResponse = {
  source: string;
  source_period: { start: string; end: string };
  location: Location;
  summary: TrafficPatternSummary;
};

export type AnomalySignal = {
  feature: string;
  value: number;
  reference: number;
  difference: number;
};

export type TrafficAnomaly = {
  timestamp: string;
  actual: number;
  predicted: number | null;
  is_anomaly: boolean;
  normality_score: number;
  z_score?: number | null;
  method?: string;
  severity: string;
  signals: AnomalySignal[];
};

export type TrafficAlert = {
  id: string;
  kind: string;
  severity: string;
  title: string;
  detail: string;
  timestamp: string;
  read: boolean;
  value_kind: string;
  context: ForecastIdentity;
};

export type TrafficAlertResponse = {
  evaluated_at: string;
  alerts: TrafficAlert[];
  unread_count: number;
  disclaimer: string;
  context: ForecastIdentity;
};

export type AlertPreferences = {
  volume_threshold: number;
  uncertainty_width_threshold: number;
  dismissed_ids: string[];
};

export type WeatherScenarioInput = Partial<
  Pick<WeatherConditions, "temp" | "rain_1h" | "snow_1h" | "clouds_all">
> & { name?: string };

export type WeatherConditions = {
  temp: number;
  rain_1h: number;
  snow_1h: number;
  clouds_all: number;
};

export type WeatherScenario = {
  context: ForecastIdentity;
  saved: boolean;
  baseline_prediction: number;
  scenario_prediction: number;
  difference: number;
  overrides: Record<string, number>;
  warnings: string[];
  units: string;
  model_version: string;
  disclaimer: string;
};

export type ScenarioLogEntry = {
  context: Partial<ForecastIdentity>;
  id: number;
  name: string;
  model_version: string;
  overrides: Record<string, number>;
  baseline_prediction: number;
  scenario_prediction: number;
  difference: number;
  created_at: string;
};

export type ForecastExplanation = ForecastIdentity & {
  horizon_hours: number;
  predicted_volume: number;
  contributions: Array<{
    feature: string;
    value: number;
    reference: number;
    prediction_difference: number;
  }>;
  global_feature_importance: Array<{ feature: string; mae_increase: number }>;
  disclaimer: string;
};

export type ShapForecastExplanation = ForecastIdentity & {
  horizon_hours: number;
  base_value: number;
  predicted_volume: number;
  contributions: Array<{
    feature: string;
    value: number;
    shap_value: number;
  }>;
  summary: string;
  disclaimer: string;
};

type Metric = {
  mae: number;
  rmse: number;
  mse?: number;
  r2?: number;
  wape?: number;
  training_seconds?: number;
  inference_ms?: number;
  artifact_kb?: number;
};
type SegmentMetric = Metric & { observations: number };

export type ModelDiagnostics = {
  residual_summary: {
    mean_residual: number;
    median_residual: number;
    p95_abs_error: number;
    underprediction_rate_pct: number;
    overprediction_rate_pct: number;
  };
  hourly_error: Array<{
    hour: number;
    observations: number;
    mae: number;
    rmse: number;
  }>;
  weekday_error: Array<{
    weekday: number;
    observations: number;
    mae: number;
    rmse: number;
  }>;
  holiday_error: Record<string, SegmentMetric>;
  volume_regime_error: Record<string, SegmentMetric>;
  worst_cases: Array<{
    timestamp: string;
    actual: number;
    predicted: number;
    error: number;
    abs_error: number;
  }>;
};

export type DriftFeature = {
  feature: string;
  train_mean: number;
  test_mean: number;
  z_shift: number;
  psi: number;
  status: string;
};

export type MonitoringReport = {
  monitoring_mode: string;
  prediction_drift?: {
    train_mean: number;
    test_mean: number;
    z_shift: number;
    psi: number;
  };
  error_drift?: {
    validation_mae: number;
    test_mae: number;
    delta_mae: number;
  };
  feature_drift?: DriftFeature[];
  disclaimer?: string;
};

export type SystemMonitoring = {
  database: {
    backend: string;
    connected: boolean;
    schema_ready: boolean;
    missing_columns?: string[];
  };
  context: ForecastIdentity;
  replay_window: {
    as_of: string;
    window_start: string | null;
    window_end: string | null;
    sample_count: number;
    issued_count: number;
    pending_observations: number;
    minimum_samples: number;
    status: string;
    metrics: Metric | null;
    scope: string;
  };
  drift_scope: string;
  evaluation_periods: Record<string, string[]>;
  sample_counts: Record<string, number>;
  service_version: string;
  build: {
    service_version: string;
    commit_sha: string | null;
    environment: string;
  };
  runtime: {
    scope: string;
    uptime_seconds: number;
    total_requests: number;
    in_flight_requests: number;
    server_error_responses: number;
    average_duration_ms: number;
    max_duration_ms: number;
    status_classes: Record<string, number>;
  };
  database_backend: string;
  copilot_configured: boolean;
  horizon_hours: number;
  available_horizons: number[];
  model_version: string;
  champion: string;
  artifact_size_kb?: number | null;
  trained_at?: string;
  latest_issue_time?: string;
  monitoring: MonitoringReport;
  evaluation: {
    validation: Record<string, Metric>;
    test: Record<string, Metric>;
  };
  interval_method?: string;
  interval_calibration?: IntervalCalibration;
  cqr_intervals?: Record<
    string,
    {
      level: number;
      quantile_adjustment: number;
      test_coverage: number;
      mean_width: number;
      p50_mae?: number;
    }
  >;
};

export type IntervalCalibration = {
  method: "cqr" | "residual_conformal";
  levels: Record<
    string,
    {
      level: number;
      test_coverage: number;
      mean_width: number;
      calibration_count?: number;
      test_count?: number;
    }
  >;
};

export type LiveFeedStatus = {
  corridor: string;
  interval_method: string;
  weather_feed: {
    provider: string;
    status: "available" | "unavailable";
    fetched_at: string;
    horizon_count: number;
    next_hours: Array<{
      target_time: string;
      horizon_hours: number;
      temp_celsius: number;
      rain_1h: number;
      snow_1h: number;
      clouds_all: number;
      wind_speed_kmh: number;
    }>;
    error: string | null;
  };
  traffic_feed: {
    provider: string;
    mode: string;
    live_connected: boolean;
    detail: string;
  };
};

export type CopilotStatus = {
  configured: boolean;
  provider: string;
  tools: string[];
  detail: string;
};

export type CopilotMessage = {
  id?: number;
  role: "user" | "assistant";
  content: string;
  tools_used: string[];
  created_at?: string;
};

export type CopilotChatResponse = {
  answer: string;
  tools_used: string[];
  model: string;
  context: ForecastIdentity;
  evidence: Array<{ tool: string; result: Record<string, unknown> }>;
};

export type ModelMetadata = {
  interval_calibration?: IntervalCalibration;
  interval_method?: "cqr" | "residual_conformal";
  cqr_intervals?: IntervalCalibration["levels"];
  model_version: string;
  model_name: string;
  horizon_hours: number;
  supported_horizons?: number[];
  available_horizons?: number[];
  target: string;
  units: string;
  data_mode: string;
  source: string;
  source_period: { start: string; end: string };
  location: Location;
  evaluation: {
    validation: Record<string, Metric>;
    test: Record<string, Metric>;
  };
  feature_count: number;
  evaluation_periods?: Record<string, string[]>;
  row_counts?: Record<string, number>;
  error_analysis?: Record<string, SegmentMetric>;
  diagnostics?: ModelDiagnostics;
  monitoring?: MonitoringReport;
  data_quality?: Record<string, number>;
  prediction_intervals?: Record<
    string,
    {
      level: number;
      quantile: number;
      test_coverage: number;
      mean_width: number;
    }
  >;
  global_feature_importance?: Array<{ feature: string; mae_increase: number }>;
  traffic_pattern_summary?: TrafficPatternSummary;
  artifact_size_kb?: number | null;
};

export type User = { id: number | string; name: string; email: string };

export type AccountSession = {
  id: string;
  current: boolean;
  expires_at: number;
};
