import { useState } from "react";
import { useProject } from "../../../project/useProject";
import { Link } from "../../../shell/router";
import { Alert, Button, Card, Spinner, Table, useFetch } from "../../../ui";
import { STATUS_LABEL } from "../types";
import type { ActionRow, ActionSummary } from "../types";

const COUNTS = ["total", "open", "in_progress", "done", "overdue"] as const;

export default function ActionBoard() {
  const { pid, members } = useProject();
  const [status, setStatus] = useState("");
  const [assignee, setAssignee] = useState("");
  const [overdue, setOverdue] = useState(false);
  const [q, setQ] = useState("");
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  if (assignee) params.set("assignee_id", assignee);
  if (overdue) params.set("overdue", "true");
  if (q.trim()) params.set("q", q.trim());
  const qs = params.toString();
  const list = useFetch<ActionRow[]>(`/api/projects/${pid}/corrective-actions${qs ? `?${qs}` : ""}`);
  const summary = useFetch<ActionSummary>(`/api/projects/${pid}/corrective-actions/summary`);

  return (
    <div>
      <p><Link to={`/projects/${pid}/safety`}>Back to safety</Link></p>
      <h1>Corrective actions</h1>
      <div className="cards">
        {COUNTS.map((k) => (
          <Card key={k}>
            <p className="muted">{k.replace("_", " ")}</p>
            <strong data-testid={`count-${k}`}>{summary.data ? summary.data[k] : "–"}</strong>
          </Card>
        ))}
      </div>
      <div className="filters">
        <div className="field"><label htmlFor="act-q">Search</label><input id="act-q" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <div className="field">
          <label htmlFor="act-status">Status</label>
          <select id="act-status" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All</option>
            {Object.entries(STATUS_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </div>
        <div className="field">
          <label htmlFor="act-assignee">Assignee</label>
          <select id="act-assignee" value={assignee} onChange={(e) => setAssignee(e.target.value)}>
            <option value="">All</option>
            {members.map((m) => <option key={m.id} value={m.id}>{m.username}</option>)}
          </select>
        </div>
        <label><input type="checkbox" checked={overdue} onChange={(e) => setOverdue(e.target.checked)} /> Overdue only</label>
      </div>
      {list.loading ? <Spinner /> : list.error || !list.data ? (
        <>
          <Alert>Failed to load corrective actions</Alert>
          <Button variant="secondary" onClick={() => { list.reload(); summary.reload(); }}>Retry</Button>
        </>
      ) : list.data.length === 0 ? <p className="empty">No corrective actions</p> : (
        <Table rows={list.data} rowKey={(a) => a.id} rowTestId="action-row" columns={[
          { header: "Finding", cell: (a) => <Link to={`/projects/${pid}/safety/findings/${a.finding_id}`}>{a.finding.number}</Link> },
          { header: "Description", cell: (a) => a.finding.description },
          { header: "Assignee", cell: (a) => a.assignee.username },
          { header: "Due date", cell: (a) => a.due_date },
          { header: "Status", cell: (a) => STATUS_LABEL[a.status] },
          { header: "Overdue", cell: (a) => (a.overdue ? <span className="badge high">Overdue</span> : "") },
        ]} />
      )}
    </div>
  );
}
