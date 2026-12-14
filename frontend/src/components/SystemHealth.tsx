import { useEffect, useState } from "react";

import { loadLiveFeeds, loadSystemMonitoring } from "../api";
import { modelName, number, sourceTime } from "../lib/format";
import { activeCalibration } from "../lib/intervals";
import type {
  ForecastIdentity,
  LiveFeedStatus,
  SystemMonitoring,
} from "../types";

export function SystemHealth({ context }: { context: ForecastIdentity }) {
  const horizon = context.horizon_hours;
  const [data, setData] = useState<SystemMonitoring | null>(null);
  const [liveFeeds, setLiveFeeds] = useState<LiveFeedStatus | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setError("");
    setData(null);
    loadSystemMonitoring(context)
      .then((res) => active && setData(res))
      .catch(
        (reason) =>
          active &&
          setError(
            reason instanceof Error
              ? reason.message
              : "System monitoring unavailable.",
          ),
      );
    loadLiveFeeds()
      .then((feeds) => active && setLiveFeeds(feeds))
      .catch(() => active && setLiveFeeds(null));
    return () => {
      active = false;
    };
  }, [horizon, context.target_time, context.model_version]);

  if (error) return <p className="scenario-error">{error}</p>;
  if (!data) return <p className="summary-note">Loading system health…</p>;

  const champVal = data.evaluation.validation[data.champion];
  const drift = data.monitoring;
  const calibration = activeCalibration(data);

  return (
    <div className="health-stack">
      <div className="pattern-stats-grid">
        <div className="mini-stat-card">
          <span>API & Model</span>
          <strong>
            v{data.service_version} · {modelName(data.champion)}
          </strong>
          <small>
            {data.artifact_size_kb
              ? `${number(data.artifact_size_kb, 1)} KB`
              : "—"}{" "}
            ·{" "}
            {champVal?.inference_ms
              ? `${champVal.inference_ms} ms batch`
              : "ready"}
            {data.build.commit_sha
              ? ` · build ${data.build.commit_sha.slice(0, 7)}`
              : " · local build"}
          </small>
        </div>
        <div className="mini-stat-card">
          <span>Database backend</span>
          <strong>{data.database_backend.toUpperCase()}</strong>
          <small>
            {!data.database.connected
              ? "Connection unavailable"
              : data.database.schema_ready
                ? "Connected · schema ready"
                : "Connected · migration required"}
          </small>
        </div>
        <div className="mini-stat-card">
          <span>API process telemetry</span>
          <strong>{number(data.runtime.average_duration_ms, 1)} ms mean</strong>
          <small>
            {data.runtime.total_requests} requests ·{" "}
            {data.runtime.server_error_responses} server errors ·{" "}
            {number(data.runtime.uptime_seconds, 0)}s uptime
          </small>
        </div>
        <div className="mini-stat-card">
          <span>AI Copilot</span>
          <strong>{data.copilot_configured ? "Configured" : "Disabled"}</strong>
          <small>
            {data.copilot_configured
              ? "Key present; provider availability requires a successful request"
              : "Set GEMINI_API_KEY on server"}
          </small>
        </div>
        <div className="mini-stat-card">
          <span>Observed replay MAE</span>
          <strong>
            {data.replay_window.metrics
              ? `${data.replay_window.metrics.mae} veh/h`
              : "Insufficient data"}
          </strong>
          <small>
            As of {sourceTime(data.replay_window.as_of, true)} ·{" "}
            {data.replay_window.sample_count} matched observations ·{" "}
            {data.replay_window.pending_observations} pending
          </small>
        </div>
        <div className="mini-stat-card">
          <span>Uncertainty calibration</span>
          <strong>
            {calibration.method === "cqr"
              ? "Conformalized quantile regression"
              : "Symmetric Conformal"}
          </strong>
          <small>
            {calibration.levels["90"]
              ? `90% test cov ${calibration.levels["90"].test_coverage.toFixed(2)}% · width ${number(calibration.levels["90"].mean_width, 2)} veh/h`
              : "Calibrated on held-out split"}
          </small>
        </div>
        {liveFeeds && (
          <div className="mini-stat-card">
            <span>External feed readiness</span>
            <strong>
              {liveFeeds.weather_feed.status === "available" &&
              liveFeeds.weather_feed.next_hours[0]
                ? `Weather: ${number(liveFeeds.weather_feed.next_hours[0].temp_celsius, 1)} °C`
                : "Weather feed offline"}
            </strong>
            <small>
              {liveFeeds.weather_feed.provider} ·{" "}
              {liveFeeds.traffic_feed.provider}
              {liveFeeds.weather_feed.status !== "available" &&
                ` · ${liveFeeds.weather_feed.error ?? "Feed unavailable"}`}
              {liveFeeds.weather_feed.next_hours[0] && (
                <>
                  {" "}
                  · Weather target{" "}
                  {new Date(
                    liveFeeds.weather_feed.next_hours[0].target_time,
                  ).toLocaleString("en-US", {
                    timeZone: "America/Chicago",
                    timeZoneName: "short",
                  })}
                </>
              )}
              {liveFeeds.weather_feed.fetched_at && (
                <>
                  {" "}
                  · Fetched{" "}
                  {new Date(liveFeeds.weather_feed.fetched_at).toISOString()}
                </>
              )}
            </small>
          </div>
        )}
      </div>
      <p className="summary-note">
        {data.replay_window.scope} Window:{" "}
        {data.replay_window.window_start ?? "none"} to{" "}
        {data.replay_window.window_end ?? "none"}. Minimum{" "}
        {data.replay_window.minimum_samples} matched observations.
      </p>

      <section className="panel">
        <div className="scenario-heading">
          <div>
            <span className="caps">HISTORICAL REPLAY DRIFT</span>
            <h3>Feature & prediction stability ({horizon}h artifact)</h3>
            <p>
              {data.drift_scope} Training:{" "}
              {data.evaluation_periods.train?.join(" to ") ?? "unavailable"} (
              {data.sample_counts.train ?? 0} samples). Test:{" "}
              {data.evaluation_periods.test?.join(" to ") ?? "unavailable"} (
              {data.sample_counts.test ?? 0} samples).
            </p>
          </div>
          <span className="pill subtle">
            {drift.monitoring_mode ?? "historical_replay"}
          </span>
        </div>
        {drift.prediction_drift && (
          <div className="shap-baseline-row">
            <span>
              Train pred mean:{" "}
              <strong>{number(drift.prediction_drift.train_mean)}</strong> veh/h
            </span>
            <span>
              Test pred mean:{" "}
              <strong>{number(drift.prediction_drift.test_mean)}</strong> veh/h
              · PSI <strong>{drift.prediction_drift.psi}</strong>
            </span>
          </div>
        )}
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Feature</th>
                <th>Train mean</th>
                <th>Test mean</th>
                <th>Z-shift</th>
                <th>PSI</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {(drift.feature_drift ?? []).map((item) => (
                <tr key={item.feature}>
                  <td>{item.feature.replaceAll("_", " ")}</td>
                  <td>{number(item.train_mean, 2)}</td>
                  <td>{number(item.test_mean, 2)}</td>
                  <td>{item.z_shift}</td>
                  <td>{item.psi}</td>
                  <td>
                    <span
                      className={`pill ${item.status === "elevated" ? "amber" : item.status === "stable" ? "green" : "subtle"}`}
                    >
                      {item.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
