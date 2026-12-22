import { useState } from "react";
import { useProject } from "../../../project/useProject";
import { Link } from "../../../shell/router";
import { Alert, Button, Field, Spinner, useFetch } from "../../../ui";
import type { WeeklySummary } from "../types";

/** The Monday of the current week as YYYY-MM-DD (local calendar). */
function thisMonday() {
  const d = new Date();
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export default function WeeklyReport() {
  const { pid } = useProject();
  const [week, setWeek] = useState(thisMonday);
  const base = `/api/projects/${pid}/meetings/weekly`;
  const state = useFetch<WeeklySummary>(week ? `${base}?week_start=${week}` : null);
  const s = state.data;

  return (
    <div>
      <p><Link to={`/projects/${pid}/meetings`}>Back to meetings</Link></p>
      <h1>Weekly report</h1>
      <Field label="Week start" id="wk-start"><input id="wk-start" type="date" value={week} onChange={(e) => setWeek(e.target.value)} /></Field>
      {week && <p><a href={`${base}/export?week_start=${week}`} download>Export CSV</a></p>}
      {state.loading ? <Spinner /> : state.error || !s ? (
        <div><Alert>Failed to load report</Alert><Button type="button" onClick={state.reload}>Retry</Button></div>
      ) : (
        <div>
          <p className="muted">{s.week_start} to {s.week_end}</p>
          <p>Meetings: <strong data-testid="count-meetings">{s.meetings}</strong></p>
          <p>Follow-ups: <strong data-testid="count-total">{s.followups_total}</strong></p>
          <p>Done: <strong data-testid="count-done">{s.followups_done}</strong></p>
          <p>Open: <strong data-testid="count-open">{s.followups_open}</strong></p>
          <table className="table">
            <thead><tr><th>Assignee</th><th>Total</th><th>Done</th></tr></thead>
            <tbody>
              {s.by_assignee.map((a) => <tr key={a.assignee_id}><td>{a.username}</td><td>{a.total}</td><td>{a.done}</td></tr>)}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
