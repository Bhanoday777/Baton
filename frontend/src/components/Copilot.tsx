import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, type CopilotAnswer, type CopilotRow, type CopilotStatus } from "../lib/api";
import { clock } from "../lib/clock";
import type { Selection } from "../map/layers";
import { Button, field, label, mono, Section } from "./ui";

const SKIP = new Set(["id", "t", "time"]);

/** The cited row, as the database returned it, so the answer can be checked. */
const describe = (row: CopilotRow) =>
  Object.entries(row)
    .filter(([k, v]) => !SKIP.has(k) && v != null)
    .map(([k, v]) => `${k.replace(/_/g, " ")} ${Array.isArray(v) ? v.join(", ") : v}`)
    .join("; ");

type Props = { status: CopilotStatus; runId: number; onSelect: (s: Selection) => void };

export function Copilot({ status, runId, onSelect }: Props) {
  const [question, setQuestion] = useState("Why did on-time drop at 7 pm?");
  const [result, setResult] = useState<CopilotAnswer | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const current = useRef(runId);

  // an answer belongs to one run; drop it (and any reply still on its way) when the run changes
  useEffect(() => {
    current.current = runId;
    setResult(null);
    setError(null);
    setBusy(false);
  }, [runId]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const answer = await api.ask(runId, question);
      if (current.current === runId) setResult(answer);
    } catch (err) {
      if (current.current === runId) setError((err as Error).message);
    } finally {
      if (current.current === runId) setBusy(false);
    }
  }

  function show(row: CopilotRow) {
    clock.pause();
    clock.seek(row.t);
    if (typeof row.order === "number") onSelect({ kind: "order", id: row.order });
    else if (typeof row.rider === "number") onSelect({ kind: "rider", id: row.rider });
  }

  return (
    <Section title="Ops copilot" aside={<span className={label}>{status.provider}</span>}>
      <form onSubmit={submit} className="space-y-2">
        <input
          className={field}
          aria-label="Question about this run"
          maxLength={500}
          required
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <Button type="submit" className="w-full" disabled={busy}>
          {busy ? "Reading the data…" : "Ask"}
        </Button>
      </form>
      {error && <p role="alert" className="mt-2 text-xs text-late">{error}</p>}
      {result && (
        <div data-testid="copilot-answer" className="mt-2 space-y-2 text-xs">
          <p className={result.answered ? "" : "text-muted"}>{result.answered ? result.answer : result.message}</p>
          {result.citations.length > 0 && (
            <>
              <h3 className={label}>Rows cited</h3>
              <ul className="space-y-1">
                {result.citations.map((row) => (
                  <li key={row.id}>
                    <button type="button" onClick={() => show(row)} className="w-full rounded-sm border border-hair p-1.5 text-left hover:border-muted">
                      <span className={`${mono} text-signal`}>{row.id}</span>
                      <span className={`${mono} ml-2 text-muted`}>{row.time}</span>
                      <span className="mt-0.5 block text-muted">{describe(row)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}
      <p className="mt-2 text-[11px] text-muted">
        {status.model} reads this run's events and metrics. It can still reason wrongly: check the cited rows.
      </p>
    </Section>
  );
}
