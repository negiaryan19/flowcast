import { useEffect, useState } from "react";

import {
  deleteScenario,
  loadRecentScenarios,
  renameScenario,
  runWeatherScenario,
} from "../api";
import { downloadFile, number, sourceTime } from "../lib/format";
import type {
  ScenarioLogEntry,
  WeatherScenario,
  WeatherScenarioInput,
} from "../types";

type Field = {
  key: keyof Omit<WeatherScenarioInput, "name">;
  label: string;
  unit: string;
  min: number;
  max: number;
  step: number;
};

const fields: Field[] = [
  { key: "temp", label: "Temperature", unit: "K", min: 180, max: 330, step: 1 },
  { key: "rain_1h", label: "Rainfall", unit: "mm", min: 0, max: 300, step: 1 },
  { key: "snow_1h", label: "Snowfall", unit: "mm", min: 0, max: 100, step: 1 },
  {
    key: "clouds_all",
    label: "Cloud cover",
    unit: "%",
    min: 0,
    max: 100,
    step: 5,
  },
];

export function WeatherScenario({ signedIn = false }: { signedIn?: boolean }) {
  const [name, setName] = useState("");
  const [values, setValues] = useState<Omit<WeatherScenarioInput, "name">>({
    rain_1h: 10,
  });
  const [result, setResult] = useState<WeatherScenario | null>(null);
  const [saved, setSaved] = useState<ScenarioLogEntry[]>([]);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editingName, setEditingName] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function refreshSaved() {
    if (!signedIn) {
      setSaved([]);
      return;
    }
    try {
      setSaved(await loadRecentScenarios(12));
    } catch {
      setSaved([]);
    }
  }

  useEffect(() => {
    void refreshSaved();
  }, [signedIn]);

  function update(
    key: keyof Omit<WeatherScenarioInput, "name">,
    value: string,
  ) {
    setResult(null);
    setValues((current) => ({
      ...current,
      [key]: value === "" ? undefined : Number(value),
    }));
  }

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setPending(true);
    try {
      const response = await runWeatherScenario({
        ...values,
        ...(name.trim() ? { name: name.trim() } : {}),
      });
      setResult(response);
      if (signedIn) await refreshSaved();
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "Scenario unavailable.",
      );
    } finally {
      setPending(false);
    }
  }

  async function handleRename(id: number) {
    if (!editingName.trim()) return;
    try {
      await renameScenario(id, editingName.trim());
      setEditingId(null);
      setEditingName("");
      await refreshSaved();
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "Unable to rename scenario.",
      );
    }
  }

  async function handleDelete(id: number) {
    try {
      await deleteScenario(id);
      await refreshSaved();
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "Unable to delete scenario.",
      );
    }
  }

  function exportSavedCsv() {
    const csv =
      "id,name,baseline,scenario,difference,overrides,created_at\n" +
      saved
        .map(
          (item) =>
            `${item.id},"${item.name.replaceAll('"', '""')}",${item.baseline_prediction},${item.scenario_prediction},${item.difference},"${JSON.stringify(item.overrides).replaceAll('"', '""')}",${item.created_at}`,
        )
        .join("\n");
    downloadFile("flowcast-scenarios.csv", csv, "text/csv;charset=utf-8");
  }

  return (
    <section className="panel scenario-panel" aria-labelledby="scenario-title">
      <div className="scenario-heading">
        <div>
          <span className="caps">COUNTERFACTUAL LAB</span>
          <h2 id="scenario-title">Weather scenario simulator</h2>
          <p>
            Change known weather inputs while traffic history and calendar stay
            fixed. Outputs are model sensitivity estimates, not causal proofs.
          </p>
        </div>
        <span className="pill subtle">Experimental</span>
      </div>
      <form onSubmit={submit} className="scenario-form">
        <div className="scenario-name-row">
          <label>
            <span>Scenario label (optional, saved when signed in)</span>
            <input
              type="text"
              maxLength={80}
              placeholder="e.g. Heavy afternoon storm"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </label>
        </div>
        <div className="scenario-inputs">
          {fields.map((field) => (
            <label key={field.key}>
              <span>{field.label}</span>
              <div>
                <input
                  type="number"
                  min={field.min}
                  max={field.max}
                  step={field.step}
                  value={values[field.key] ?? ""}
                  onChange={(event) => update(field.key, event.target.value)}
                />
                <small>{field.unit}</small>
              </div>
              <input
                type="range"
                aria-label={`${field.label} slider`}
                min={field.min}
                max={field.max}
                step={field.step}
                value={
                  values[field.key] ?? (field.key === "temp" ? 283 : field.min)
                }
                onChange={(event) => update(field.key, event.target.value)}
              />
            </label>
          ))}
        </div>
        <div className="scenario-actions">
          <button className="primary-button" disabled={pending}>
            {pending ? "Running scenario…" : "Run scenario"}
          </button>
          <button
            type="button"
            className="secondary-button"
            onClick={() => {
              setName("");
              setValues({ rain_1h: 10 });
              setResult(null);
              setError("");
            }}
          >
            Reset
          </button>
        </div>
      </form>
      {error && (
        <p className="scenario-error" role="alert">
          {error}
        </p>
      )}
      {result && (
        <div className="scenario-result" aria-live="polite">
          <div>
            <span>Baseline</span>
            <strong>{number(result.baseline_prediction, 1)}</strong>
          </div>
          <div>
            <span>Scenario</span>
            <strong>{number(result.scenario_prediction, 1)}</strong>
          </div>
          <div className={result.difference >= 0 ? "increase" : "decrease"}>
            <span>Change</span>
            <strong>
              {result.difference >= 0 ? "+" : ""}
              {number(result.difference, 1)}
              {result.baseline_prediction > 0
                ? ` (${((result.difference / result.baseline_prediction) * 100).toFixed(1)}%)`
                : ""}
            </strong>
          </div>
          {result.warnings.length > 0 && (
            <div className="scenario-warnings" role="status">
              {result.warnings.map((warning) => (
                <p key={warning}>Warning: {warning}</p>
              ))}
            </div>
          )}
          <p>{result.disclaimer}</p>
        </div>
      )}
      <div className="saved-scenarios">
        <div className="saved-scenarios-head">
          <h3>Saved user scenarios</h3>
          {saved.length > 0 && (
            <button
              type="button"
              className="text-button"
              onClick={exportSavedCsv}
            >
              Export scenarios CSV
            </button>
          )}
        </div>
        {!signedIn ? (
          <p className="summary-note">
            Sign in with a local/workspace account to save, rename, duplicate,
            or delete scenarios.
          </p>
        ) : !saved.length ? (
          <p className="summary-note">
            No saved scenarios yet. Run a scenario above to store it in your
            account history.
          </p>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Overrides</th>
                  <th>Scenario</th>
                  <th>Delta</th>
                  <th>Saved</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {saved.map((item) => (
                  <tr key={item.id}>
                    <td>
                      {editingId === item.id ? (
                        <span className="inline-rename">
                          <input
                            aria-label="Scenario name"
                            value={editingName}
                            onChange={(e) => setEditingName(e.target.value)}
                          />
                          <button
                            type="button"
                            className="text-button"
                            onClick={() => void handleRename(item.id)}
                          >
                            Save
                          </button>
                        </span>
                      ) : (
                        item.name || `Scenario #${item.id}`
                      )}
                    </td>
                    <td>
                      {Object.entries(item.overrides)
                        .map(([k, v]) => `${k}=${v}`)
                        .join(", ")}
                    </td>
                    <td>{number(item.scenario_prediction, 1)}</td>
                    <td>
                      {item.difference >= 0 ? "+" : ""}
                      {number(item.difference, 1)}
                    </td>
                    <td>{sourceTime(item.created_at, true)}</td>
                    <td className="scenario-row-actions">
                      <button
                        type="button"
                        className="text-button"
                        onClick={() => {
                          setValues(item.overrides);
                          setName(
                            `${item.name || `Scenario #${item.id}`} copy`,
                          );
                        }}
                      >
                        Duplicate
                      </button>
                      <button
                        type="button"
                        className="text-button"
                        onClick={() => {
                          setEditingId(item.id);
                          setEditingName(item.name || `Scenario #${item.id}`);
                        }}
                      >
                        Rename
                      </button>
                      <button
                        type="button"
                        className="text-button"
                        onClick={() => void handleDelete(item.id)}
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
