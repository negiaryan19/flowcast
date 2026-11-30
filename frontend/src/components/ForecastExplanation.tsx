import { useState } from "react";

import { explainForecast } from "../api";
import { number } from "../lib/format";
import type { ForecastExplanation as Explanation } from "../types";

export function ForecastExplanation({ horizon }: { horizon: number }) {
  const [result, setResult] = useState<Explanation | null>(null);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function explain() {
    setPending(true);
    setError("");
    try {
      setResult(await explainForecast(horizon));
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

  return (
    <section className="forecast-explanation">
      <button
        className="text-button"
        onClick={() => void explain()}
        disabled={pending}
      >
        {pending ? "Explaining forecast…" : "Explain this forecast"}
      </button>
      {error && <p role="alert">{error}</p>}
      {result && (
        <div className="explanation-list" aria-live="polite">
          <strong>Top model associations</strong>
          {result.contributions.slice(0, 3).map((item) => (
            <div key={item.feature}>
              <span>{item.feature.replaceAll("_", " ")}</span>
              <b
                className={
                  item.prediction_difference >= 0 ? "positive" : "negative"
                }
              >
                {item.prediction_difference >= 0 ? "+" : ""}
                {number(item.prediction_difference, 1)} veh/h
              </b>
            </div>
          ))}
          <small>{result.disclaimer}</small>
        </div>
      )}
    </section>
  );
}
