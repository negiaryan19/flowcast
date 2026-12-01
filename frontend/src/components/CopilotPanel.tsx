import { useEffect, useState } from "react";

import {
  clearCopilotHistory,
  getCopilotHistory,
  getCopilotStatus,
  sendCopilotQuestion,
} from "../api";
import type { CopilotMessage, CopilotStatus } from "../types";

const SUGGESTED = [
  "Why is traffic predicted at this level for the current forecast?",
  "Which model has the lowest validation and test error?",
  "How does rainfall affect the one-hour forecast?",
  "Show the historically busiest and quietest hours.",
];

export function CopilotPanel({
  horizon,
  signedIn,
}: {
  horizon: number;
  signedIn: boolean;
}) {
  const [status, setStatus] = useState<CopilotStatus | null>(null);
  const [messages, setMessages] = useState<CopilotMessage[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    getCopilotStatus()
      .then((res) => active && setStatus(res))
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    if (!signedIn) {
      setMessages([]);
      return;
    }
    getCopilotHistory()
      .then((res) => active && setMessages(res))
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [signedIn]);

  async function ask(text: string) {
    const trimmed = text.trim();
    if (!trimmed || busy) return;
    setError("");
    setBusy(true);
    setMessages((prev) => [
      ...prev,
      { role: "user", content: trimmed, tools_used: [] },
    ]);
    setQuestion("");
    try {
      const reply = await sendCopilotQuestion(trimmed, horizon);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: reply.answer,
          tools_used: reply.tools_used,
        },
      ]);
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Unable to reach AI Copilot.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function resetChat() {
    setError("");
    if (signedIn) {
      try {
        await clearCopilotHistory();
      } catch {}
    }
    setMessages([]);
  }

  return (
    <section className="panel copilot-panel">
      <div className="scenario-heading">
        <div>
          <span className="caps">GROUNDED TOOL-CALLING ASSISTANT</span>
          <h2>FlowCast AI Copilot</h2>
          <p>
            Answers strictly from verified FlowCast forecasts, diagnostics,
            anomalies, and weather scenarios.
          </p>
        </div>
        <span className={`pill ${status?.configured ? "green" : "subtle"}`}>
          {status?.configured ? "Provider active" : "Key required"}
        </span>
      </div>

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
              ? "Ask a question about forecasts, model metrics, weather sensitivity, or traffic patterns."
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
          placeholder={
            status?.configured
              ? "Ask about forecasts, anomalies, or weather sensitivity…"
              : "Configure GEMINI_API_KEY on server to enable chat"
          }
          disabled={!status?.configured || busy}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <button
          className="primary-button"
          type="submit"
          disabled={!status?.configured || busy || !question.trim()}
        >
          {busy ? "Analyzing…" : "Ask Copilot"}
        </button>
        {messages.length > 0 && (
          <button
            type="button"
            className="secondary-button"
            onClick={() => void resetChat()}
          >
            Clear
          </button>
        )}
      </form>
    </section>
  );
}
