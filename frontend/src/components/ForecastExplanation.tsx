import { useEffect, useState } from "react";

import { explainForecast, explainForecastShap } from "../api";
import { number } from "../lib/format";
import type {
  ForecastExplanation as SensitivityExplanation,
  ShapForecastExplanation,
} from "../types";

export function ForecastExplanation({
  horizon,
  expandedByDefault = false,
}: {
  horizon: number;
  expandedByDefault?: boolean;
}) {
  const [mode, setMode] = useState<"shap" | "sensitivity">("shap");
  const [shapResult, setShapResult] = useState<ShapForecastExplanation | null>(
    null,
  );
  const [sensitivityResult, setSensitivityResult] =
    useState<SensitivityExplanation | null>(null);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function explain(selectedMode = mode) {
    setPending(true);
    setError("");
    try {
      if (selectedMode === "shap") {
        setShapResult(await explainForecastShap(horizon));
      } else {
        setSensitivityResult(await explainForecast(horizon));
      }
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Forecast explanation is unavailable.",
      );
    } finally {
      setPending(false);
    }
  }

  useEffect(() => {
    setShapResult(null);
    setSensitivityResult(null);
    if (expandedByDefault) {
      void explain(mode);
    }
  }, [horizon, expandedByDefault]);

  const activeItems =
    mode === "shap"
      ? (shapResult?.contributions ?? []).slice(0, 6).map((item) => ({
          feature: item.feature,
          value: item.value,
          delta: item.shap_value,
        }))
      : (sensitivityResult?.contributions ?? []).slice(0, 6).map((item) => ({
          feature: item.feature,
          value: item.value,
          delta: item.prediction_difference,
        }));
  const maxAbs = Math.max(
    1,
    ...activeItems.map((item) => Math.abs(item.delta)),
  );
  const hasOutput =
    (mode === "shap" && shapResult) ||
    (mode === "sensitivity" && sensitivityResult);

  return (
    <section className="forecast-explanation">
      <div className="explain-actions">
        <button
          className="text-button"
          type="button"
          onClick={() => void explain(mode)}
          disabled={pending}
        >
          {pending ? "Explaining forecast…" : "Explain this forecast"}
        </button>
        <div className="mode-toggle" role="group" aria-label="Explanation mode">
          <button
            type="button"
            className={mode === "shap" ? "active" : ""}
            onClick={() => {
              setMode("shap");
              if (hasOutput) void explain("shap");
            }}
          >
            SHAP
          </button>
          <button
            type="button"
            className={mode === "sensitivity" ? "active" : ""}
            onClick={() => {
              setMode("sensitivity");
              if (hasOutput) void explain("sensitivity");
            }}
          >
            Sensitivity
          </button>
        </div>
      </div>
      {error && <p role="alert">{error}</p>}
      {hasOutput && (
        <div className="explanation-list" aria-live="polite">
          {mode === "shap" && shapResult && (
            <div className="shap-baseline-row">
              <span>
                Base: <strong>{number(shapResult.base_value)}</strong> veh/h
              </span>
              <span>
                Final: <strong>{number(shapResult.predicted_volume)}</strong>{" "}
                veh/h
              </span>
            </div>
          )}
          {mode === "shap" && shapResult?.summary && (
            <p className="explain-summary">{shapResult.summary}</p>
          )}
          {activeItems.map((item) => {
            const pct = Math.min(100, (Math.abs(item.delta) / maxAbs) * 100);
            return (
              <div className="explain-bar-row" key={item.feature}>
                <div className="explain-label">
                  <span>{item.feature.replaceAll("_", " ")}</span>
                  <b className={item.delta >= 0 ? "positive" : "negative"}>
                    {item.delta >= 0 ? "+" : ""}
                    {number(item.delta, 1)} veh/h
                  </b>
                </div>
                <div className="explain-track" aria-hidden="true">
                  <span
                    className={`explain-fill ${item.delta >= 0 ? "positive" : "negative"}`}
                    style={{ width: `${Math.max(4, pct)}%` }}
                  />
                </div>
              </div>
            );
          })}
          <small>
            {mode === "shap"
              ? shapResult?.disclaimer
              : sensitivityResult?.disclaimer}
          </small>
        </div>
      )}
    </section>
  );
}
