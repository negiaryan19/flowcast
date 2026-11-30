import { useEffect, useMemo, useState } from "react";

import { loadTrafficPattern } from "../api";
import { number } from "../lib/format";
import type { TrafficPatternPoint } from "../types";

const days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function TrafficHeatmap() {
  const [points, setPoints] = useState<TrafficPatternPoint[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    loadTrafficPattern()
      .then((data) => active && setPoints(data))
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

  const maximum = useMemo(
    () => Math.max(...points.map((point) => point.mean_volume), 1),
    [points],
  );
  const bySlot = useMemo(
    () =>
      new Map(points.map((point) => [`${point.weekday}-${point.hour}`, point])),
    [points],
  );

  if (error) return <p className="heatmap-message">{error}</p>;
  if (!points.length)
    return <p className="heatmap-message">Calculating historical patterns…</p>;

  return (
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
      {days.map((day, weekday) => (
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
                    ? `${day} ${hour}:00 · ${number(point.mean_volume)} veh/h`
                    : "No observation"
                }
                style={{ opacity: intensity || 0.08 }}
              />
            );
          })}
        </div>
      ))}
      <p>
        Each cell is the mean observed volume at the I-94 recorder. Darker cells
        indicate higher traffic.
      </p>
    </div>
  );
}
