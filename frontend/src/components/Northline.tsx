import { useEffect, useRef, useState } from "react";
import { request } from "../api";

type Summary = {
  segments: { road_id: string; road_name: string }[];
  quality: { missing_windows: number; duplicates_removed: number };
};
type Forecast = {
  identity: {
    road_id: string;
    issue_time: string;
    target_time: string;
    horizon_minutes: number;
  };
  targets: Record<
    string,
    {
      forecast: number | string | null;
      observed: number | string | null;
      units: string;
      model: string;
      model_version: string;
      prediction_intervals: Record<string, number[]>;
      class_probabilities?: number[] | null;
    }
  >;
};
type History = {
  timestamp: string;
  traffic_volume: number | null;
  avg_speed: number | null;
};

export function Northline() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [road, setRoad] = useState("NL-001");
  const [horizon, setHorizon] = useState(30);
  const [issue, setIssue] = useState("");
  const [forecast, setForecast] = useState<Forecast | null>(null);
  const [history, setHistory] = useState<History[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const controller = new AbortController();
    request<Summary>("/api/v1/northline/summary", { signal: controller.signal })
      .then((value) => {
        setSummary(value);
        if (value.segments.length) setRoad(value.segments[0].road_id);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setForecast(null);
    setError("");
    const query = new URLSearchParams({
      road_id: road,
      horizon: String(horizon),
    });
    if (issue) query.set("issue_time", issue);
    Promise.all([
      request<Forecast>(`/api/v1/northline/forecast?${query}`, {
        signal: controller.signal,
      }),
      request<History[]>(
        `/api/v1/northline/history?road_id=${encodeURIComponent(road)}&limit=48`,
        { signal: controller.signal },
      ),
    ])
      .then(([value, rows]) => {
        if (!controller.signal.aborted) {
          setForecast(value);
          setHistory(rows);
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [road, horizon, issue]);
  return (
    <section className="panel northline-panel" aria-label="Northline corridor">
      <h2>Northline corridor · 25 segments</h2>
      <p>
        Historical assignment observations. Volume is vehicles per 30-minute
        window. No live traffic feed. Source timezone is unconfirmed.
      </p>
      <div className="toolbar">
        <label>
          Road segment{" "}
          <select
            aria-label="Road segment"
            value={road}
            onChange={(e) => setRoad(e.target.value)}
          >
            {(
              summary?.segments ?? [{ road_id: "NL-001", road_name: "NL-001" }]
            ).map((segment) => (
              <option key={segment.road_id} value={segment.road_id}>
                {segment.road_name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Northline forecast horizon{" "}
          <select
            value={horizon}
            onChange={(e) => setHorizon(Number(e.target.value))}
          >
            {[30, 60, 90, 120].map((value) => (
              <option key={value} value={value}>
                {value} minutes
              </option>
            ))}
          </select>
        </label>
        <label>
          Forecast issue time{" "}
          <input
            type="datetime-local"
            step="1800"
            value={issue}
            onChange={(e) => setIssue(e.target.value)}
          />
        </label>
        <button onClick={() => setIssue("")}>Latest recorded context</button>
      </div>
      {loading && <p role="status">Loading selected Northline forecast…</p>}
      {error && <p role="alert">{error}</p>}
      {forecast && (
        <>
          <p>
            Issued: {forecast.identity.issue_time} · Target window starts:{" "}
            {forecast.identity.target_time}
          </p>
          <div style={{ overflowX: "auto" }}>
            <table>
              <thead>
                <tr>
                  <th>Target</th>
                  <th>Forecast</th>
                  <th>Recorded target</th>
                  <th>90% prediction interval</th>
                  <th>Model</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(forecast.targets).map(([name, target]) => (
                  <tr key={name}>
                    <th>{name.replaceAll("_", " ")}</th>
                    <td>
                      {typeof target.forecast === "number"
                        ? target.forecast.toFixed(3)
                        : (target.forecast ?? "Unavailable")}{" "}
                      {target.units}
                    </td>
                    <td>{target.observed ?? "Not recorded"}</td>
                    <td>
                      {target.prediction_intervals["0.9"]
                        ?.map((value) => value.toFixed(1))
                        .join(" – ") ??
                        (target.class_probabilities
                          ? `Largest class probability: ${(100 * Math.max(...target.class_probabilities)).toFixed(1)}% (uncalibrated)`
                          : "Not a regression interval")}
                    </td>
                    <td>
                      {target.model} · {target.model_version}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p>
            Recorded target values are retrospective comparison data, not inputs
            available at forecast issue time. Accident risk is an estimated
            probability; recorded accidents are binary outcomes.
          </p>
          <NorthlineDetails
            key={`${forecast.identity.road_id}-${forecast.identity.horizon_minutes}-${forecast.identity.issue_time}`}
            forecast={forecast}
          />
        </>
      )}
      {summary && (
        <p>
          Quality audit: {summary.quality.missing_windows.toLocaleString()}{" "}
          missing windows; {summary.quality.duplicates_removed.toLocaleString()}{" "}
          duplicates removed. Unknown observations are not fabricated.
        </p>
      )}
      <details>
        <summary>Recent recorded observations (latest 48 windows)</summary>
        <table>
          <thead>
            <tr>
              <th>Window start</th>
              <th>Vehicles / 30 min</th>
              <th>Speed km/h</th>
            </tr>
          </thead>
          <tbody>
            {history.map((row) => (
              <tr key={row.timestamp}>
                <td>{row.timestamp}</td>
                <td>{row.traffic_volume ?? "Missing"}</td>
                <td>{row.avg_speed ?? "Missing"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </section>
  );
}

type Analysis = {
  available?: boolean;
  reason?: string;
  prediction?: number;
  base_value?: number;
  units?: string;
  contributions?: { feature: string; contribution: number }[];
  targets?: Record<
    string,
    {
      forecast: number;
      units: string;
      scenario?: { simulated: number; difference: number };
    }
  >;
  status?: string;
  sample_count?: number;
  window_start?: string;
  as_of?: string;
  mae?: number;
  rmse?: number;
  bias?: number;
};
function NorthlineDetails({ forecast }: { forecast: Forecast }) {
  const controller = useRef<AbortController | null>(null);
  const [result, setResult] = useState<Analysis | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [weather, setWeather] = useState({
    temperature: 25,
    rainfall: 0,
    visibility: 5000,
  });
  useEffect(() => () => controller.current?.abort(), []);
  async function run(kind: "explanation" | "scenario" | "monitoring") {
    controller.current?.abort();
    const active = new AbortController();
    controller.current = active;
    setBusy(true);
    setResult(null);
    setError("");
    const query = new URLSearchParams({
      road_id: forecast.identity.road_id,
      horizon: String(forecast.identity.horizon_minutes),
      issue_time: forecast.identity.issue_time,
      as_of: forecast.identity.issue_time,
    });
    if (kind === "scenario")
      Object.entries(weather).forEach(([key, value]) =>
        query.set(key, String(value)),
      );
    try {
      const response = await request<Analysis>(
        `/api/v1/northline/${kind}?${query}`,
        { signal: active.signal },
      );
      if (!active.signal.aborted) setResult(response);
    } catch (e) {
      if (!active.signal.aborted) setError((e as Error).message);
    } finally {
      if (!active.signal.aborted) setBusy(false);
    }
  }
  return (
    <div>
      <div className="toolbar">
        <button disabled={busy} onClick={() => void run("explanation")}>
          Explain Northline forecast (SHAP)
        </button>
        <button disabled={busy} onClick={() => void run("monitoring")}>
          Check observed model errors
        </button>
      </div>
      <details>
        <summary>Weather scenario for this forecast</summary>
        <form
          className="toolbar"
          onSubmit={(event) => {
            event.preventDefault();
            void run("scenario");
          }}
        >
          {(
            [
              ["temperature", "Temperature °C", -60, 60],
              ["rainfall", "Hourly rainfall mm", 0, 300],
              ["visibility", "Visibility m", 0, 100000],
            ] as const
          ).map(([key, label, min, max]) => (
            <label key={key}>
              {label}
              <input
                type="number"
                required
                min={min}
                max={max}
                step="any"
                value={weather[key]}
                onChange={(event) => {
                  controller.current?.abort();
                  setResult(null);
                  setBusy(false);
                  setWeather({ ...weather, [key]: Number(event.target.value) });
                }}
              />
            </label>
          ))}
          <button disabled={busy} type="submit">
            Estimate changed weather
          </button>
        </form>
        <p>
          Changes available weather inputs only. Results are model estimates,
          not measured traffic or causal effects.
        </p>
      </details>
      {busy && <p role="status">Computing for the selected forecast…</p>}
      {error && <p role="alert">{error}</p>}
      {result && (
        <div
          aria-label="Northline analysis result"
          style={{ overflowX: "auto" }}
        >
          {result.available === false && <p>{result.reason}</p>}
          {result.contributions && (
            <>
              <p>
                SHAP explains {result.prediction?.toFixed(2)} {result.units}.
                Model baseline: {result.base_value?.toFixed(2)}. Largest
                contributions shown below.
              </p>
              <table>
                <thead>
                  <tr>
                    <th>Input feature</th>
                    <th>Contribution ({result.units})</th>
                  </tr>
                </thead>
                <tbody>
                  {result.contributions.slice(0, 12).map((item) => (
                    <tr key={item.feature}>
                      <td>
                        {item.feature
                          .replaceAll("numeric__", "")
                          .replaceAll("categorical__", "")
                          .replaceAll("_", " ")}
                      </td>
                      <td>{item.contribution.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
          {result.targets && (
            <table>
              <thead>
                <tr>
                  <th>Target</th>
                  <th>Baseline</th>
                  <th>Simulated</th>
                  <th>Difference</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(result.targets)
                  .filter(([, target]) => target.scenario)
                  .map(([name, target]) => (
                    <tr key={name}>
                      <th>
                        {name.replaceAll("_", " ")} ({target.units})
                      </th>
                      <td>{target.forecast.toFixed(2)}</td>
                      <td>{target.scenario!.simulated.toFixed(2)}</td>
                      <td>{target.scenario!.difference.toFixed(2)}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          )}
          {result.status && (
            <>
              <p>
                Observation availability window: {result.window_start} –{" "}
                {result.as_of}. {result.sample_count} matched observations.
              </p>
              {result.status === "insufficient_data" ? (
                <p>
                  Insufficient data: at least 30 matched observations are
                  required.
                </p>
              ) : (
                <p>
                  MAE: {result.mae?.toFixed(2)} · RMSE:{" "}
                  {result.rmse?.toFixed(2)} · Bias: {result.bias?.toFixed(2)}{" "}
                  {result.units}
                </p>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
