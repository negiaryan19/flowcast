import { useEffect, useRef, useState } from "react";
import { request, requestFile } from "../api";

type Summary = {
  segments: { road_id: string; road_name: string }[];
  quality: { missing_windows: number; duplicates_removed: number };
};
type AnalysisContext = {
  road_id: string;
  issue_time: string;
  target_time: string;
  horizon_minutes: number;
  target: string;
  model_family: "classical" | "sequence";
  model: string;
  model_version: string;
};
type Forecast = {
  analysis_context?: AnalysisContext;
  analysis_capabilities?: Record<
    "explanation" | "scenario" | "monitoring",
    boolean
  >;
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
      model_family?: "classical" | "sequence";
      prediction_intervals: Record<string, number[]>;
      class_probabilities?: number[] | null;
    }
  >;
  sequence_fallback_reason?: string;
};
type AnomalyEvent = {
  road_id: string;
  road_name: string;
  timestamp: string;
  avg_speed: number;
  baseline_speed: number;
  speed_drop_pct: number;
  severity: string;
};
type History = {
  timestamp: string;
  traffic_volume: number | null;
  avg_speed: number | null;
};
type AnalyticsView =
  "forecast" | "heatmap" | "comparison" | "models" | "confidence" | "weather";
type HeatmapResponse = {
  start: string;
  end: string;
  rows: {
    road_id: string;
    timestamp: string;
    congestion_level: string | null;
    observed_window: boolean;
    traffic_volume: number | null;
    avg_speed: number | null;
  }[];
};
type ComparisonResponse = {
  start: string;
  end: string;
  rows: {
    road_id: string;
    road_name: string;
    mean_volume: number;
    mean_speed: number;
    mean_travel_minutes: number;
    incident_windows: number;
    recorded_windows: number;
  }[];
};
type EvaluationResponse = {
  horizon_minutes: number;
  version: string;
  targets: Record<
    string,
    {
      champion: string;
      candidates: Record<string, { test: Record<string, number | number[][]> }>;
      intervals: Record<
        string,
        { coverage: number; mean_width: number; calibration_count: number }
      >;
    }
  >;
};
type SequenceResponse = {
  classical_champion: string;
  classical_test_rmse: number;
  rows: {
    model: string;
    length: number;
    validation_rmse: number;
    test_rmse: number;
    test_mae: number;
    test_samples: number;
    beats_classical: boolean;
  }[];
};
type WeatherResponse = {
  start: string;
  end: string;
  interpretation: string;
  rows: {
    weather_condition: string;
    mean_volume: number;
    mean_speed: number;
    mean_travel_minutes: number;
    mean_rainfall: number;
    recorded_windows: number;
  }[];
};

export function Northline() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [summaryError, setSummaryError] = useState("");
  const [summaryAttempt, setSummaryAttempt] = useState(0);
  const [road, setRoad] = useState("NL-001");
  const [horizon, setHorizon] = useState(30);
  const [modelFamily, setModelFamily] = useState<"classical" | "sequence">(
    "classical",
  );
  const [issue, setIssue] = useState("");
  const [forecast, setForecast] = useState<Forecast | null>(null);
  const [history, setHistory] = useState<History[]>([]);
  const [anomalies, setAnomalies] = useState<AnomalyEvent[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [analyticsView, setAnalyticsView] = useState<AnalyticsView>("forecast");
  const [rangeStart, setRangeStart] = useState("");
  const [rangeEnd, setRangeEnd] = useState("");
  const [exportRoads, setExportRoads] = useState<string[]>(["NL-001"]);
  const [exportError, setExportError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setSummary(null);
    setSummaryError("");
    request<Summary>("/api/v1/northline/summary", { signal: controller.signal })
      .then((value) => {
        if (controller.signal.aborted) return;
        setSummary(value);
        setSummaryError("");
        if (value.segments.length) {
          setRoad((prev) =>
            value.segments.some((item) => item.road_id === prev)
              ? prev
              : value.segments[0].road_id,
          );
        } else {
          setLoading(false);
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) {
          setSummaryError(e.message);
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [summaryAttempt]);
  useEffect(() => {
    if (!summary || summary.segments.length === 0) return;
    const controller = new AbortController();
    setLoading(true);
    setForecast(null);
    setError("");
    const query = new URLSearchParams({
      road_id: road,
      horizon: String(horizon),
    });
    if (issue) query.set("issue_time", issue);
    if (modelFamily === "sequence") query.set("model_family", "sequence");
    Promise.all([
      request<Forecast>(`/api/v1/northline/forecast?${query}`, {
        signal: controller.signal,
      }),
      request<History[]>(
        `/api/v1/northline/history?road_id=${encodeURIComponent(road)}&limit=48`,
        { signal: controller.signal },
      ),
      request<{ events: AnomalyEvent[] }>(
        `/api/v1/northline/anomalies?road_id=${encodeURIComponent(road)}&limit=5`,
        { signal: controller.signal },
      ).catch(() => ({ events: [] })),
    ])
      .then(([value, rows, anomalyData]) => {
        if (!controller.signal.aborted) {
          setForecast(value);
          setHistory(rows);
          setAnomalies(anomalyData?.events ?? []);
          const day = value.identity.issue_time.slice(0, 10);
          setRangeStart(day);
          setRangeEnd(day);
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [summary, road, horizon, issue, modelFamily]);
  if (summaryError) {
    return (
      <section
        className="panel northline-panel"
        aria-label="Northline corridor"
      >
        <h2>Northline corridor · 25 segments</h2>
        <div role="alert" className="northline-unavailable">
          <p>
            {summaryError}. Assignment CSVs and generated Northline artifacts
            stay local outside cloud builds; prepare them locally with{" "}
            <code>python scripts/reproduce_northline.py --source PATH</code> or
            inspect UCI I-94 forecasts in Overview.
          </p>
          <button
            type="button"
            className="secondary-button"
            onClick={() => setSummaryAttempt((count) => count + 1)}
          >
            Retry availability
          </button>
        </div>
      </section>
    );
  }
  if (!summary) {
    return (
      <section
        className="panel northline-panel"
        aria-label="Northline corridor"
      >
        <h2>Northline corridor · 25 segments</h2>
        <p role="status">Checking Northline corridor availability…</p>
      </section>
    );
  }
  if (summary.segments.length === 0) {
    return (
      <section
        className="panel northline-panel"
        aria-label="Northline corridor"
      >
        <h2>Northline corridor · 25 segments</h2>
        <p role="status">No Northline segments are available in this build.</p>
      </section>
    );
  }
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
        <label>
          Volume model family{" "}
          <select
            aria-label="Volume model family"
            value={modelFamily}
            onChange={(e) =>
              setModelFamily(e.target.value as "classical" | "sequence")
            }
          >
            <option value="classical">Classical (GBDT)</option>
            <option value="sequence">Deep Sequence (BiLSTM / GRU)</option>
          </select>
        </label>
        <button onClick={() => setIssue("")}>Latest recorded context</button>
      </div>
      <div
        className="northline-tabs"
        role="tablist"
        aria-label="Northline views"
      >
        {(
          [
            ["forecast", "Forecast replay"],
            ["heatmap", "Congestion heatmap"],
            ["comparison", "Road comparison"],
            ["models", "Model performance"],
            ["confidence", "Prediction confidence"],
            ["weather", "Weather patterns"],
          ] as const
        ).map(([value, label]) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={analyticsView === value}
            className={analyticsView === value ? "active" : ""}
            onClick={() => setAnalyticsView(value)}
          >
            {label}
          </button>
        ))}
      </div>
      {analyticsView !== "forecast" &&
        forecast &&
        (analyticsView === "models" || analyticsView === "confidence" ? (
          <NorthlineModelView view={analyticsView} horizon={horizon} />
        ) : (
          <NorthlineNetworkView
            key={`${analyticsView}-${rangeStart}-${rangeEnd}`}
            view={analyticsView}
            start={rangeStart}
            end={rangeEnd}
          />
        ))}
      {forecast && (
        <NorthlineDataTools
          summary={summary}
          forecast={forecast}
          start={rangeStart}
          end={rangeEnd}
          selectedRoads={exportRoads}
          error={exportError}
          onStart={setRangeStart}
          onEnd={setRangeEnd}
          onRoads={setExportRoads}
          onError={setExportError}
        />
      )}
      <div hidden={analyticsView !== "forecast"}>
        {loading && <p role="status">Loading selected Northline forecast…</p>}
        {error && <p role="alert">{error}</p>}
        {forecast && (
          <>
            <p>
              Issued: {forecast.identity.issue_time} · Target window starts:{" "}
              {forecast.identity.target_time}
            </p>
            {forecast.sequence_fallback_reason && (
              <p role="status">
                Sequence fallback: {forecast.sequence_fallback_reason}
              </p>
            )}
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
                          (name === "accident_risk" &&
                          typeof target.forecast === "number"
                            ? `Calibrated risk probability: ${(100 * target.forecast).toFixed(2)}% (Platt scaled)`
                            : target.class_probabilities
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
              Recorded target values are retrospective comparison data, not
              inputs available at forecast issue time. Accident risk is an
              estimated probability; recorded accidents are binary outcomes.
            </p>
            <NorthlineDetails
              key={`${forecast.identity.road_id}-${forecast.identity.horizon_minutes}-${forecast.identity.issue_time}-${forecast.targets.traffic_volume.model}-${forecast.targets.traffic_volume.model_version}`}
              forecast={forecast}
            />
          </>
        )}
        {summary && (
          <p>
            Quality audit: {summary.quality.missing_windows.toLocaleString()}{" "}
            missing windows;{" "}
            {summary.quality.duplicates_removed.toLocaleString()} duplicates
            removed. Unknown observations are not fabricated.
          </p>
        )}
        {anomalies.length > 0 && (
          <details>
            <summary>
              Sudden speed-drop change points ({anomalies.length} recent)
            </summary>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Timestamp</th>
                    <th>Observed speed</th>
                    <th>Trailing baseline</th>
                    <th>Drop</th>
                    <th>Severity</th>
                  </tr>
                </thead>
                <tbody>
                  {anomalies.map((event) => (
                    <tr key={`${event.road_id}-${event.timestamp}`}>
                      <td>{event.timestamp}</td>
                      <td>{event.avg_speed} km/h</td>
                      <td>{event.baseline_speed} km/h</td>
                      <td>-{event.speed_drop_pct}%</td>
                      <td>{event.severity}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        )}
        <details>
          <summary>Recent recorded observations (latest 48 windows)</summary>
          {history.length === 0 ? (
            <p role="status">
              No recorded observations available for this segment.
            </p>
          ) : (
            <div className="table-scroll">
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
            </div>
          )}
        </details>
      </div>
    </section>
  );
}

function NorthlineNetworkView({
  view,
  start,
  end,
}: {
  view: "heatmap" | "comparison" | "weather";
  start: string;
  end: string;
}) {
  const [result, setResult] = useState<
    HeatmapResponse | ComparisonResponse | WeatherResponse | null
  >(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const controller = new AbortController();
    if (!start || !end) return;
    const query = new URLSearchParams({
      start: `${start}T00:00:00`,
      end: `${end}T23:59:59`,
    });
    setLoading(true);
    setError("");
    setResult(null);
    request<HeatmapResponse | ComparisonResponse | WeatherResponse>(
      `/api/v1/northline/${view === "weather" ? "weather-analysis" : view}?${query}`,
      { signal: controller.signal },
    )
      .then((value) => {
        if (!controller.signal.aborted) setResult(value);
      })
      .catch((reason: Error) => {
        if (!controller.signal.aborted) setError(reason.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [end, start, view]);
  if (loading) return <p role="status">Loading {view.replace("-", " ")}…</p>;
  if (error) return <p role="alert">{error}</p>;
  if (!result) return null;
  if (view === "weather") {
    const weather = result as WeatherResponse;
    return (
      <section aria-labelledby="northline-weather-title">
        <h3 id="northline-weather-title">Weather and recorded traffic</h3>
        <p>
          {weather.interpretation}. Values compare recorded windows and do not
          estimate a causal effect.
        </p>
        {weather.rows.length === 0 ? (
          <p role="status">No recorded weather rows match this date range.</p>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Weather</th>
                  <th>Recorded windows</th>
                  <th>Mean vehicles / 30 min</th>
                  <th>Mean speed km/h</th>
                  <th>Mean travel min</th>
                  <th>Mean rainfall mm</th>
                </tr>
              </thead>
              <tbody>
                {weather.rows.map((row) => (
                  <tr key={row.weather_condition}>
                    <th>{row.weather_condition}</th>
                    <td>{row.recorded_windows.toLocaleString()}</td>
                    <td>{row.mean_volume.toFixed(1)}</td>
                    <td>{row.mean_speed.toFixed(1)}</td>
                    <td>{row.mean_travel_minutes.toFixed(2)}</td>
                    <td>{row.mean_rainfall.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    );
  }
  if (view === "comparison") {
    const rows = (result as ComparisonResponse).rows;
    return (
      <section aria-labelledby="northline-comparison-title">
        <h3 id="northline-comparison-title">Recorded road comparison</h3>
        <p>Descriptive measurements for the selected replay day.</p>
        {rows.length === 0 ? (
          <p role="status">No recorded road rows match this date range.</p>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Road</th>
                  <th>Mean vehicles / 30 min</th>
                  <th>Mean speed km/h</th>
                  <th>Mean travel min</th>
                  <th>Incident windows</th>
                  <th>Recorded windows</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.road_id}>
                    <th>{row.road_name}</th>
                    <td>{row.mean_volume.toFixed(1)}</td>
                    <td>{row.mean_speed.toFixed(1)}</td>
                    <td>{row.mean_travel_minutes.toFixed(2)}</td>
                    <td>{row.incident_windows}</td>
                    <td>{row.recorded_windows}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    );
  }
  const rows = (result as HeatmapResponse).rows;
  if (rows.length === 0) {
    return (
      <section aria-labelledby="northline-heatmap-title">
        <h3 id="northline-heatmap-title">Recorded congestion heatmap</h3>
        <p role="status">No recorded congestion rows match this date range.</p>
      </section>
    );
  }
  const timestamps = [...new Set(rows.map((row) => row.timestamp))];
  const roads = [...new Set(rows.map((row) => row.road_id))];
  const cells = new Map(
    rows.map((row) => [`${row.road_id}|${row.timestamp}`, row]),
  );
  return (
    <section aria-labelledby="northline-heatmap-title">
      <h3 id="northline-heatmap-title">Recorded congestion heatmap</h3>
      <p>
        Each cell is a historical 30-minute observation. Empty cells were not
        recorded.
      </p>
      <div className="table-scroll northline-heatmap">
        <table>
          <thead>
            <tr>
              <th>Road</th>
              {timestamps.map((timestamp) => (
                <th key={timestamp}>{timestamp.slice(11, 16)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {roads.map((roadId) => (
              <tr key={roadId}>
                <th>{roadId}</th>
                {timestamps.map((timestamp) => {
                  const cell = cells.get(`${roadId}|${timestamp}`);
                  const level = cell?.observed_window
                    ? (cell.congestion_level ?? "Missing")
                    : "Missing";
                  return (
                    <td
                      key={timestamp}
                      className={`congestion-${level.toLowerCase().replaceAll(" ", "-")}`}
                      title={`${roadId} ${timestamp}: ${level}; ${cell?.traffic_volume ?? "missing"} vehicles`}
                    >
                      <span className="sr-only">{level}</span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

function NorthlineDataTools({
  summary,
  forecast,
  start,
  end,
  selectedRoads,
  error,
  onStart,
  onEnd,
  onRoads,
  onError,
}: {
  summary: Summary | null;
  forecast: Forecast;
  start: string;
  end: string;
  selectedRoads: string[];
  error: string;
  onStart: (value: string) => void;
  onEnd: (value: string) => void;
  onRoads: (value: string[]) => void;
  onError: (value: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const toggleRoad = (roadId: string) =>
    onRoads(
      selectedRoads.includes(roadId)
        ? selectedRoads.filter((item) => item !== roadId)
        : [...selectedRoads, roadId],
    );
  async function exportCsv() {
    setBusy(true);
    onError("");
    const query = new URLSearchParams({
      start: `${start}T00:00:00`,
      end: `${end}T23:59:59`,
    });
    selectedRoads.forEach((roadId) => query.append("road_id", roadId));
    try {
      saveBlob(
        await requestFile(`/api/v1/northline/export.csv?${query}`),
        "northline-observations.csv",
      );
    } catch (reason) {
      onError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <details className="northline-data-tools">
      <summary>Data range and evidence exports</summary>
      <div className="toolbar">
        <label>
          Range start
          <input
            aria-label="Northline range start"
            type="date"
            value={start}
            max={end}
            onChange={(event) => onStart(event.target.value)}
          />
        </label>
        <label>
          Range end
          <input
            aria-label="Northline range end"
            type="date"
            value={end}
            min={start}
            onChange={(event) => onEnd(event.target.value)}
          />
        </label>
      </div>
      <fieldset>
        <legend>Roads included in CSV</legend>
        <div className="northline-road-options">
          {summary?.segments.map((segment) => (
            <label key={segment.road_id}>
              <input
                type="checkbox"
                checked={selectedRoads.includes(segment.road_id)}
                onChange={() => toggleRoad(segment.road_id)}
              />
              {segment.road_name}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="toolbar">
        <button
          type="button"
          disabled={busy || !start || !end || selectedRoads.length === 0}
          onClick={() => void exportCsv()}
        >
          {busy ? "Preparing CSV…" : "Export selected observations (CSV)"}
        </button>
        <button
          type="button"
          onClick={() =>
            saveBlob(
              new Blob([JSON.stringify(forecast, null, 2)], {
                type: "application/json",
              }),
              "northline-selected-forecast.json",
            )
          }
        >
          Export selected forecast (JSON)
        </button>
      </div>
      <p>
        CSV contains recorded historical observations. JSON contains the
        selected forecast identity, predictions and retrospective targets.
      </p>
      {selectedRoads.length === 0 && (
        <p>Select at least one road for CSV export.</p>
      )}
      {error && <p role="alert">{error}</p>}
    </details>
  );
}

function metric(value: number | number[][] | undefined, percent = false) {
  if (typeof value !== "number") return "—";
  return percent ? `${(value * 100).toFixed(1)}%` : value.toFixed(2);
}

function NorthlineModelView({
  view,
  horizon,
}: {
  view: "models" | "confidence";
  horizon: number;
}) {
  const [evaluation, setEvaluation] = useState<EvaluationResponse | null>(null);
  const [sequences, setSequences] = useState<SequenceResponse | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    setEvaluation(null);
    setSequences(null);
    const calls: [
      Promise<EvaluationResponse>,
      Promise<SequenceResponse> | null,
    ] = [
      request(`/api/v1/northline/evaluation?horizon=${horizon}`, {
        signal: controller.signal,
      }),
      view === "models"
        ? request(`/api/v1/northline/sequences?horizon=${horizon}`, {
            signal: controller.signal,
          })
        : null,
    ];
    Promise.all([calls[0], calls[1]])
      .then(([evaluationResult, sequenceResult]) => {
        if (!controller.signal.aborted) {
          setEvaluation(evaluationResult);
          setSequences(sequenceResult);
        }
      })
      .catch((reason: Error) => {
        if (!controller.signal.aborted) setError(reason.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [horizon, view]);
  if (loading) return <p role="status">Loading verified model evidence…</p>;
  if (error) return <p role="alert">{error}</p>;
  if (!evaluation) return null;
  if (view === "confidence") {
    const rows = Object.entries(evaluation.targets).filter(
      ([, target]) => Object.keys(target.intervals).length > 0,
    );
    return (
      <section aria-labelledby="northline-confidence-title">
        <h3 id="northline-confidence-title">
          Held-out prediction interval calibration
        </h3>
        <p>
          Coverage and width were measured on the chronological test partition;
          calibration used an earlier partition.
        </p>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Target</th>
                <th>Level</th>
                <th>Empirical coverage</th>
                <th>Mean width</th>
                <th>Calibration samples</th>
              </tr>
            </thead>
            <tbody>
              {rows.flatMap(([name, target]) =>
                Object.entries(target.intervals).map(([level, interval]) => (
                  <tr key={`${name}-${level}`}>
                    <th>{name.replaceAll("_", " ")}</th>
                    <td>{`${Number(level) * 100}%`}</td>
                    <td>{metric(interval.coverage, true)}</td>
                    <td>{interval.mean_width.toFixed(2)}</td>
                    <td>{interval.calibration_count.toLocaleString()}</td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
      </section>
    );
  }
  return (
    <section aria-labelledby="northline-model-title">
      <h3 id="northline-model-title">Champion model scoreboard</h3>
      <p>
        Champions were selected on validation results. Metrics below use the
        untouched chronological test partition.
      </p>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Target</th>
              <th>Champion</th>
              <th>Test samples</th>
              <th>MAE</th>
              <th>RMSE</th>
              <th>WAPE</th>
              <th>Macro F1 / ROC AUC</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(evaluation.targets).map(([name, target]) => {
              const test = target.candidates[target.champion]?.test ?? {};
              return (
                <tr key={name}>
                  <th>{name.replaceAll("_", " ")}</th>
                  <td>{target.champion.replaceAll("_", " ")}</td>
                  <td>
                    {typeof test.sample_count === "number"
                      ? test.sample_count.toLocaleString()
                      : "—"}
                  </td>
                  <td>{metric(test.mae)}</td>
                  <td>{metric(test.rmse)}</td>
                  <td>{metric(test.wape)}</td>
                  <td>{metric(test.macro_f1 ?? test.roc_auc, true)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {sequences && (
        <>
          <h3>Sequence model comparison</h3>
          <p>
            The classical {sequences.classical_champion.replaceAll("_", " ")}{" "}
            champion scored RMSE {sequences.classical_test_rmse.toFixed(2)}.
            Sequence models remain research candidates unless they beat that
            value.
          </p>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Model</th>
                  <th>Input windows</th>
                  <th>Validation RMSE</th>
                  <th>Test RMSE</th>
                  <th>Test MAE</th>
                  <th>Test samples</th>
                  <th>Promotion</th>
                </tr>
              </thead>
              <tbody>
                {sequences.rows.map((row) => (
                  <tr key={row.model}>
                    <th>{row.model.toUpperCase()}</th>
                    <td>{row.length}</td>
                    <td>{row.validation_rmse.toFixed(2)}</td>
                    <td>{row.test_rmse.toFixed(2)}</td>
                    <td>{row.test_mae.toFixed(2)}</td>
                    <td>{row.test_samples.toLocaleString()}</td>
                    <td>{row.beats_classical ? "Eligible" : "Not promoted"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

type Analysis = {
  analysis_context?: AnalysisContext;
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
  const volume = forecast.targets.traffic_volume;
  const context: AnalysisContext = forecast.analysis_context ?? {
    ...forecast.identity,
    target: "traffic_volume",
    model_family:
      volume.model_family ??
      (volume.model_version.endsWith("-seq") ? "sequence" : "classical"),
    model: volume.model,
    model_version: volume.model_version,
  };
  const capabilities = forecast.analysis_capabilities ?? {
    explanation: context.model_family === "classical",
    scenario: context.model_family === "classical",
    monitoring: context.model_family === "classical",
  };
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
    if (!capabilities[kind]) return;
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
      target_time: context.target_time,
      model_family: context.model_family,
      model_version: context.model_version,
      model: context.model,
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
      if (!active.signal.aborted) {
        const returned = response.analysis_context;
        if (
          !returned ||
          Object.entries(context).some(
            ([key, value]) => returned[key as keyof AnalysisContext] !== value,
          )
        ) {
          throw new Error(
            "Analysis does not match the selected Northline model. Refresh the forecast.",
          );
        }
        setResult(response);
      }
    } catch (e) {
      if (!active.signal.aborted) setError((e as Error).message);
    } finally {
      if (!active.signal.aborted) setBusy(false);
    }
  }
  return (
    <div>
      <p>
        Analysis model: {context.model.replaceAll("_", " ")} ·{" "}
        {context.model_version}
      </p>
      {context.model_family === "sequence" && (
        <p role="status">
          SHAP, weather scenarios and stored error monitoring are unavailable
          for this sequence model. Select Classical champions to analyze that
          model.
        </p>
      )}
      <div className="toolbar">
        <button
          disabled={busy || !capabilities.explanation}
          onClick={() => void run("explanation")}
        >
          Explain Northline forecast (SHAP)
        </button>
        <button
          disabled={busy || !capabilities.monitoring}
          onClick={() => void run("monitoring")}
        >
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
          <button disabled={busy || !capabilities.scenario} type="submit">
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
            <>
              <p>
                Scenario baselines for{" "}
                {(result.analysis_context?.model ?? context.model).replaceAll(
                  "_",
                  " ",
                )}{" "}
                ·{" "}
                {result.analysis_context?.model_version ??
                  context.model_version}
                .
              </p>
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
                        <td>
                          {typeof target.forecast === "number"
                            ? target.forecast.toFixed(2)
                            : String(target.forecast)}
                        </td>
                        <td>{target.scenario!.simulated.toFixed(2)}</td>
                        <td>{target.scenario!.difference.toFixed(2)}</td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </>
          )}
          {result.status && (
            <>
              <p>
                Model:{" "}
                {(result.analysis_context?.model ?? context.model).replaceAll(
                  "_",
                  " ",
                )}{" "}
                ·{" "}
                {result.analysis_context?.model_version ??
                  context.model_version}
                . Observation availability window: {result.window_start} –{" "}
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
