import { useEffect, useState } from "react";

import { loadSystemMonitoring } from "../api";
import { modelName, number, sourceTime } from "../lib/format";
import type { SystemMonitoring } from "../types";

export function SystemHealth({ horizon }: { horizon: number }) {
  const [data, setData] = useState<SystemMonitoring | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setError("");
    loadSystemMonitoring(horizon)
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
    return () => {
      active = false;
    };
  }, [horizon]);

  if (error) return <p className="scenario-error">{error}</p>;
  if (!data) return <p className="summary-note">Loading system health…</p>;

  const champVal = data.evaluation.validation[data.champion];
  const drift = data.monitoring;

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
          </small>
        </div>
        <div className="mini-stat-card">
          <span>Database backend</span>
          <strong>{data.database_backend.toUpperCase()}</strong>
          <small>User-scoped persistence</small>
        </div>
        <div className="mini-stat-card">
          <span>AI Copilot</span>
          <strong>{data.copilot_configured ? "Configured" : "Disabled"}</strong>
          <small>
            {data.copilot_configured
              ? "Server key active"
              : "Set GEMINI_API_KEY on server"}
          </small>
        </div>
        <div className="mini-stat-card">
          <span>Error drift (Val → Test)</span>
          <strong>
            {drift.error_drift
              ? `${drift.error_drift.delta_mae >= 0 ? "+" : ""}${drift.error_drift.delta_mae} veh/h`
              : "—"}
          </strong>
          <small>
            Latest issue:{" "}
            {data.latest_issue_time
              ? sourceTime(data.latest_issue_time, true)
              : "—"}
          </small>
        </div>
      </div>

      <section className="panel">
        <div className="scenario-heading">
          <div>
            <span className="caps">HISTORICAL REPLAY DRIFT</span>
            <h3>Feature & prediction stability ({horizon}h artifact)</h3>
            <p>
              {drift.disclaimer ??
                "Compares chronological training and held-out test periods."}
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
