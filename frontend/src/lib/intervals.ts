import type { IntervalCalibration } from "../types";

export function activeCalibration(model: {
  interval_calibration?: IntervalCalibration;
  interval_method?: string;
  cqr_intervals?: IntervalCalibration["levels"];
  prediction_intervals?: IntervalCalibration["levels"];
}): IntervalCalibration {
  if (model.interval_calibration) return model.interval_calibration;
  const method = model.interval_method === "cqr" ? "cqr" : "residual_conformal";
  return {
    method,
    levels:
      (method === "cqr" ? model.cqr_intervals : model.prediction_intervals) ??
      {},
  };
}
