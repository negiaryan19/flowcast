import { useEffect, useMemo, useState } from "react";

import {
  loadTrafficAnomalies,
  loadTrafficPattern,
  loadTrafficSummary,
} from "../api";
import { downloadFile, number, sourceTime } from "../lib/format";
import type {
  ForecastIdentity,
  TrafficAnomaly,
  TrafficPatternPoint,
  TrafficPatternSummary,
} from "../types";

const days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function TrafficHeatmap({ context }: { context: ForecastIdentity }) {
  const horizon = context.horizon_hours;
  const [points, setPoints] = useState<TrafficPatternPoint[]>([]);
  const [summary, setSummary] = useState<TrafficPatternSummary | null>(null);
  const [anomalies, setAnomalies] = useState<TrafficAnomaly[]>([]);
  const [dayFilter, setDayFilter] = useState<"all" | "weekday" | "weekend">(
    "all",
  );
  const [error, setError] = useState("");
  const [anomalyError, setAnomalyError] = useState("");
  const [anomalyLoading, setAnomalyLoading] = useState(true);

  useEffect(() => {
    let active = true;
    Promise.all([loadTrafficPattern(), loadTrafficSummary().catch(() => null)])
      .then(([patternData, summaryData]) => {
        if (!active) return;
        setPoints(patternData);
        if (summaryData) setSummary(summaryData.summary);
      })
      .catch(
        (reason) =>
          active &&
          setError(
            reason instanceof Error
              ? reason.message
              : "Pattern data unavailable.",
          ),
      );
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    setAnomalyError("");
    setAnomalyLoading(true);
    setAnomalies([]);
    loadTrafficAnomalies(context, 72)
      .then((data) => active && setAnomalies(data))
      .catch(
        (reason) =>
          active &&
          setAnomalyError(
            reason instanceof Error
              ? reason.message
              : "Anomaly scores unavailable.",
          ),
      )
      .finally(() => active && setAnomalyLoading(false));
    return () => {
      active = false;
    };
  }, [horizon, context.target_time, context.model_version]);

  const maximum = useMemo(
    () => Math.max(...points.map((point) => point.mean_volume), 1),
    [points],
  );
  const bySlot = useMemo(
    () =>
      new Map(points.map((point) => [`${point.weekday}-${point.hour}`, point])),
    [points],
  );
  const visibleDays = useMemo(() => {
    if (dayFilter === "weekday")
      return days.slice(0, 5).map((d, i) => [d, i] as const);
    if (dayFilter === "weekend")
      return days.slice(5).map((d, i) => [d, i + 5] as const);
    return days.map((d, i) => [d, i] as const);
  }, [dayFilter]);

  function exportHeatmapCsv() {
    const csv =
      "weekday,hour,mean_volume_veh_h,observations\n" +
      points
        .map(
          (p) =>
            `${days[p.weekday] ?? p.weekday},${p.hour},${p.mean_volume},${p.observations}`,
        )
        .join("\n");
    downloadFile("flowcast-traffic-heatmap.csv", csv, "text/csv;charset=utf-8");
  }

  if (error) return <p className="heatmap-message">{error}</p>;
  if (!points.length)
    return <p className="heatmap-message">Calculating historical patterns…</p>;

  return (
    <div className="intelligence-stack">
      {summary && (
        <div className="pattern-stats-grid" aria-label="Observed pattern stats">
          <div className="mini-stat-card">
            <span>Peak hour</span>
            <strong>{String(summary.peak_hour).padStart(2, "0")}:00</strong>
            <small>{number(summary.peak_hour_mean)} veh/h avg</small>
          </div>
          <div className="mini-stat-card">
            <span>Quietest hour</span>
            <strong>{String(summary.quietest_hour).padStart(2, "0")}:00</strong>
            <small>{number(summary.quietest_hour_mean)} veh/h avg</small>
          </div>
          <div className="mini-stat-card">
            <span>Weekday vs weekend</span>
            <strong>
              {number(summary.weekday_mean)} / {number(summary.weekend_mean)}
            </strong>
            <small>Mean observed veh/h</small>
          </div>
          <div className="mini-stat-card">
            <span>Holiday vs non-holiday</span>
            <strong>
              {number(summary.holiday_mean)} /{" "}
              {number(summary.non_holiday_mean)}
            </strong>
            <small>P90: {number(summary.p90_volume)} veh/h</small>
          </div>
        </div>
      )}

      <div className="heatmap-toolbar">
        <div className="mode-toggle" role="group" aria-label="Filter days">
          {(["all", "weekday", "weekend"] as const).map((option) => (
            <button
              key={option}
              type="button"
              className={dayFilter === option ? "active" : ""}
              onClick={() => setDayFilter(option)}
            >
              {option === "all"
                ? "All days"
                : option === "weekday"
                  ? "Weekdays"
                  : "Weekends"}
            </button>
          ))}
        </div>
        <button
          type="button"
          className="secondary-button"
          onClick={exportHeatmapCsv}
        >
          Export heatmap CSV
        </button>
      </div>

      <div
        className="traffic-heatmap"
        role="grid"
        aria-label="Observed traffic by weekday and hour"
      >
        <div className="heatmap-hours" aria-hidden="true">
          {Array.from({ length: 24 }, (_, hour) => (
            <span key={hour}>{hour % 3 === 0 ? hour : ""}</span>
          ))}
        </div>
        {visibleDays.map(([day, weekday]) => (
          <div className="heatmap-row" role="row" key={day}>
            <span className="heatmap-day">{day}</span>
            {Array.from({ length: 24 }, (_, hour) => {
              const point = bySlot.get(`${weekday}-${hour}`);
              const intensity = point
                ? Math.max(0.08, point.mean_volume / maximum)
                : 0;
              return (
                <span
                  className="heatmap-cell"
                  key={hour}
                  role="gridcell"
                  title={
                    point
                      ? `${day} ${hour}:00 · ${number(point.mean_volume)} veh/h (${point.observations} obs)`
                      : "No observation"
                  }
                  style={{ opacity: intensity || 0.08 }}
                />
              );
            })}
          </div>
        ))}
        <p>
          Each cell is the mean observed volume at the I-94 recorder. Darker
          cells indicate higher traffic.
        </p>
      </div>

      <section className="anomaly-section">
        <div className="scenario-heading">
          <div>
            <span className="caps">ISOLATION FOREST + Z-SCORE</span>
            <h3>
              Observed anomalies through {sourceTime(context.issue_time, true)}
            </h3>
            <p>
              Highlights historical hours outside the training operating
              envelope; these are statistical signals, not confirmed accidents
              or closures.
            </p>
          </div>
          <span className="pill subtle">
            {anomalyLoading ? "Loading…" : `${anomalies.length} flagged`}
          </span>
        </div>
        {anomalyError ? (
          <p className="heatmap-message">{anomalyError}</p>
        ) : anomalyLoading ? (
          <p className="heatmap-message">Loading observed anomalies…</p>
        ) : !anomalies.length ? (
          <p className="heatmap-message">
            No anomalies exceeded thresholds among the retained observations
            through this selection (up to 72 eligible records).
          </p>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Timestamp</th>
                  <th>Observed</th>
                  <th>Method</th>
                  <th>Score / Z</th>
                  <th>Severity</th>
                  <th>Top signal</th>
                </tr>
              </thead>
              <tbody>
                {anomalies.map((item) => (
                  <tr key={item.timestamp}>
                    <td>{sourceTime(item.timestamp, true)}</td>
                    <td>{number(item.actual)}</td>
                    <td>{item.method ?? "isolation_forest"}</td>
                    <td>
                      {item.normality_score.toFixed(3)}
                      {item.z_score !== undefined && item.z_score !== null
                        ? ` · Z ${item.z_score}`
                        : ""}
                    </td>
                    <td>
                      <span
                        className={`pill ${item.severity === "high" ? "amber" : "subtle"}`}
                      >
                        {item.severity}
                      </span>
                    </td>
                    <td>
                      {item.signals[0]
                        ? `${item.signals[0].feature.replaceAll("_", " ")} (${item.signals[0].difference >= 0 ? "+" : ""}${number(item.signals[0].difference)})`
                        : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
