import { useEffect, useState } from "react";
import { api } from "../../../api";
import { useProject } from "../../../project/useProject";
import { Link, useParams } from "../../../shell/router";
import { Alert, Async, Button, Card, Field, useFetch } from "../../../ui";
import type { User } from "../../../types";
import { STATUS_LABEL } from "../types";
import type { ActionHistoryItem, ActionRow, Finding } from "../types";

export default function FindingDetail() {
  const { pid, members, isManager } = useProject();
  const { fid } = useParams();
  const state = useFetch<Finding>(`/api/projects/${pid}/findings/${fid}`);
  const me = useFetch<User>("/api/auth/me");
  const base = `/api/projects/${pid}/findings/${fid}/action`;
  const [action, setAction] = useState<ActionRow | null>(null);
  const [history, setHistory] = useState<ActionHistoryItem[]>([]);
  const [tick, setTick] = useState(0);
  const [assignee, setAssignee] = useState("");
  const [due, setDue] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    (async () => {
      const rows = await api<ActionRow[]>(`/api/projects/${pid}/corrective-actions`);
      const a = rows.find((r) => r.finding_id === Number(fid)) ?? null;
      const h = a ? await api<ActionHistoryItem[]>(`${base}/history`) : [];
      if (!live) return;
      setAction(a); setHistory(h);
      if (a) { setAssignee(String(a.assignee.id)); setDue(a.due_date); }
    })().catch((e: Error) => live && setError(e.message));
    return () => { live = false; };
  }, [pid, fid, tick, base]);

  async function send(path: string, method: string, body: unknown): Promise<boolean> {
    try {
      await api(path, { method, body });
      setError("");
      return true;
    } catch (err) {
      setError((err as Error).message);
      return false;
    } finally {
      setTick((t) => t + 1);
    }
  }

  const assignValue = assignee || String(members[0]?.id ?? "");
  const canAct = !!action && action.status !== "done" && (isManager || action.assignee.id === me.data?.id);
  const complete = () => {
    if (!note.trim()) return setError("Note is required");
    void send(`${base}/status`, "POST", { status: "done", note: note.trim() }).then((ok) => ok && setNote(""));
  };

  return (
    <div>
      <Async state={state}>
        {(f) => (
          <>
            <p><Link to={`/projects/${pid}/safety/inspections/${f.inspection_id}`}>Back to inspection</Link></p>
            <Card>
              <h1>{f.number}</h1>
              <p><span className={`badge ${f.severity}`}>{f.severity}</span></p>
              <p>{f.description}</p>
            </Card>
          </>
        )}
      </Async>
      <Card>
        <h2>Corrective action</h2>
        <p>Status: <strong data-testid="action-status">{action ? STATUS_LABEL[action.status] : "No action"}</strong>
          {action?.overdue && <> <span className="badge high">Overdue</span></>}</p>
        {action?.completion_note && <p>Completion note: {action.completion_note}</p>}
        <Field label="Assignee" id="act-assignee">
          <select id="act-assignee" value={assignValue} onChange={(e) => setAssignee(e.target.value)}>
            {members.map((m) => <option key={m.id} value={m.id}>{m.username}</option>)}
          </select>
        </Field>
        <Field label="Due date" id="act-due"><input id="act-due" type="date" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
        <Button disabled={!isManager} onClick={() => (due ? void send(base, "PUT", { assignee_id: Number(assignValue), due_date: due }) : setError("Due date is required"))}>Assign</Button>
        <Field label="Completion note" id="act-note"><textarea id="act-note" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        <Button variant="secondary" disabled={!canAct || action?.status !== "open"} onClick={() => send(`${base}/status`, "POST", { status: "in_progress", note: "" })}>Start</Button>{" "}
        <Button disabled={!canAct} onClick={complete}>Complete</Button>
        {error && <Alert>{error}</Alert>}
        <h3>History</h3>
        {history.map((h) => (
          <p key={h.id} data-testid="history-item">
            {h.created_at} · {h.actor.username}: {h.from_status ?? "none"} → {h.to_status}{h.note && ` · ${h.note}`}
          </p>
        ))}
      </Card>
    </div>
  );
}
