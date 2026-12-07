import { useEffect, useRef, useState } from "react";

import {
  clearCopilotHistory,
  getCopilotHistory,
  getCopilotStatus,
  sendCopilotQuestion,
} from "../api";
import type { CopilotMessage, CopilotStatus, ForecastIdentity } from "../types";

const SUGGESTED = [
  "Why is traffic predicted at this level for the current forecast?",
  "Which model has the lowest validation and test error?",
  "Compare a rain scenario for the selected forecast.",
  "Show the historically busiest and quietest hours.",
  "Summarize the Northline 25-segment corridor summary and quality status.",
  "Compare Northline corridor segments and inspect NL-001 forecasts at 60 minutes.",
];

export function CopilotPanel({
  context,
  signedIn,
}: {
  context: ForecastIdentity;
  signedIn: boolean;
}) {
  const [status, setStatus] = useState<CopilotStatus | null>(null);
  const [messages, setMessages] = useState<CopilotMessage[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [statusError, setStatusError] = useState("");
  const [statusAttempt, setStatusAttempt] = useState(0);
  const generation = useRef(0);
  useEffect(
    () => () => {
      ++generation.current;
    },
    [],
  );

  useEffect(() => {
    let active = true;
    setStatusError("");
    setStatus(null);
    getCopilotStatus()
      .then((res) => active && setStatus(res))
      .catch(
        () =>
          active &&
          setStatusError("Copilot status is unavailable. Please retry."),
      );
    return () => {
      active = false;
    };
  }, [statusAttempt]);

  useEffect(() => {
    let active = true;
    const requestId = generation.current;
    if (!signedIn) {
      setMessages([]);
      return;
    }
    getCopilotHistory()
      .then(
        (res) => active && requestId === generation.current && setMessages(res),
      )
      .catch(
        () =>
          active &&
          setError(
            "Saved conversation could not be loaded. Your new questions remain available.",
          ),
      );
    return () => {
      active = false;
    };
  }, [signedIn]);

  async function ask(text: string) {
    const trimmed = text.trim();
    if (trimmed.length < 2 || trimmed.length > 1000 || busy) return;
    const requestId = ++generation.current;
    setError("");
    setBusy(true);
    setMessages((prev) => [
      ...prev,
      { role: "user", content: trimmed, tools_used: [] },
    ]);
    setQuestion("");
    try {
      const reply = await sendCopilotQuestion(trimmed, context);
      if (requestId !== generation.current) return;
      if (
        reply.context.target_time !== context.target_time ||
        reply.context.horizon_hours !== context.horizon_hours ||
        reply.context.model_version !== context.model_version ||
        reply.context.issue_time !== context.issue_time
      )
        throw new Error(
          "Copilot answer belongs to a different forecast. Please retry.",
        );
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: reply.answer,
          tools_used: reply.tools_used,
        },
      ]);
    } catch (reason) {
      if (requestId === generation.current)
        setError(
          reason instanceof Error
            ? reason.message
            : "Unable to reach AI Copilot.",
        );
    } finally {
      if (requestId === generation.current) setBusy(false);
    }
  }

  async function resetChat() {
    ++generation.current;
    setBusy(true);
    setError("");
    if (signedIn) {
      try {
        await clearCopilotHistory();
      } catch {
        setError(
          "Could not clear saved conversation. Please retry; messages have been preserved.",
        );
        setBusy(false);
        return;
      }
    }
    setMessages([]);
    setBusy(false);
  }

  return (
    <section className="panel copilot-panel">
      <div className="scenario-heading">
        <div>
          <span className="caps">GROUNDED TOOL-CALLING ASSISTANT</span>
          <h2>FlowCast AI Copilot</h2>
          <p>
            Backend evidence for +{context.horizon_hours}h, target{" "}
            {context.target_time} (source local time). Previous messages retain
            their original forecast context.
          </p>
        </div>
        <span className={`pill ${status?.configured ? "green" : "subtle"}`}>
          {statusError
            ? "Unavailable"
            : !status
              ? "Checking provider…"
              : status.configured
                ? "Key configured"
                : "Key required"}
        </span>
      </div>

      {statusError && (
        <div role="alert">
          <p>{statusError}</p>
          <button
            type="button"
            className="secondary-button"
            onClick={() => setStatusAttempt((n) => n + 1)}
          >
            Retry Copilot status
          </button>
        </div>
      )}

      {status && !status.configured && (
        <div className="copilot-disabled" role="status">
          <strong>Copilot disabled on this server</strong>
          <p>
            {status.detail} Supported tools ready on backend:{" "}
            <code>{status.tools.join(", ")}</code>.
          </p>
        </div>
      )}

      <div className="copilot-suggestions">
        {SUGGESTED.map((item) => (
          <button
            key={item}
            type="button"
            className="suggestion-chip"
            disabled={!status?.configured || busy}
            onClick={() => void ask(item)}
          >
            {item}
          </button>
        ))}
      </div>

      <div className="copilot-thread" aria-live="polite">
        {!messages.length ? (
          <p className="summary-note">
            {status?.configured
              ? "Ask about I-94 hourly forecasts, model metrics, weather sensitivity, or the separate Northline 25-segment corridor."
              : "Configure GEMINI_API_KEY in .env and restart the API to chat with the Copilot."}
          </p>
        ) : (
          messages.map((msg, idx) => (
            <div key={msg.id ?? idx} className={`copilot-msg ${msg.role}`}>
              <span className="copilot-role">
                {msg.role === "user" ? "You" : "FlowCast Copilot"}
              </span>
              <p>{msg.content}</p>
              {msg.tools_used.length > 0 && (
                <div className="copilot-tools">
                  {msg.tools_used.map((tool, tIdx) => (
                    <span className="pill subtle" key={`${tool}-${tIdx}`}>
                      {tool}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))
        )}
      </div>

      {error && (
        <p className="scenario-error" role="alert">
          {error}
        </p>
      )}

      <form
        className="copilot-form"
        onSubmit={(e) => {
          e.preventDefault();
          void ask(question);
        }}
      >
        <input
          type="text"
          aria-label="Ask FlowCast Copilot"
          minLength={2}
          maxLength={1000}
          placeholder={
            status?.configured
              ? "Ask about I-94 forecasts, Northline corridor, or weather sensitivity…"
              : "Configure GEMINI_API_KEY on server to enable chat"
          }
          disabled={!status?.configured || busy}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <button
          className="primary-button"
          type="submit"
          disabled={!status?.configured || busy || question.trim().length < 2}
        >
          {busy ? "Analyzing…" : "Ask Copilot"}
        </button>
        {messages.length > 0 && (
          <button
            type="button"
            className="secondary-button"
            disabled={busy}
            onClick={() => void resetChat()}
          >
            Clear
          </button>
        )}
      </form>
    </section>
  );
}
