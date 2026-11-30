export type Location = {
  id: string;
  name: string;
  region: string;
  latitude: number;
  longitude: number;
  coordinate_note?: string;
};

export type Forecast = {
  location: Location;
  issue_time: string;
  target_time: string;
  horizon_hours: number;
  predicted_volume: number;
  units: string;
  model_version: string;
  model_name: string;
  data_mode: string;
  source: string;
  prediction_intervals: Record<
    string,
    { level: number; lower: number; upper: number }
  >;
};

export type HistoryPoint = {
  timestamp: string;
  actual: number;
  predicted: number;
};

export type TrafficPatternPoint = {
  weekday: number;
  hour: number;
  mean_volume: number;
  observations: number;
};

export type WeatherScenarioInput = Partial<
  Pick<WeatherConditions, "temp" | "rain_1h" | "snow_1h" | "clouds_all">
>;

export type WeatherConditions = {
  temp: number;
  rain_1h: number;
  snow_1h: number;
  clouds_all: number;
};

export type WeatherScenario = {
  baseline_prediction: number;
  scenario_prediction: number;
  difference: number;
  overrides: WeatherScenarioInput;
  units: string;
  model_version: string;
  disclaimer: string;
};

export type ForecastExplanation = {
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

type Metric = { mae: number; rmse: number };
type SegmentMetric = Metric & { observations: number };

export type ModelMetadata = {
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
  data_quality?: Record<string, number>;
};

export type User = { id: number | string; name: string; email: string };
