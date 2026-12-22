import { useState } from "react";
import { useProject } from "../../../project/useProject";
import { Link } from "../../../shell/router";
import { Alert, Button, Field, Spinner, Table, useFetch } from "../../../ui";
import type { FollowupWithMeeting } from "../types";

export default function FollowupList() {
  const { pid, members } = useProject();
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [assignee, setAssignee] = useState("");
  const [status, setStatus] = useState("");
  const q = new URLSearchParams();
  if (from) q.set("from", from);
  if (to) q.set("to", to);
  if (assignee) q.set("assignee_id", assignee);
  if (status) q.set("done", status);
  const state = useFetch<FollowupWithMeeting[]>(`/api/projects/${pid}/followups?${q}`);

  return (
    <div>
      <p><Link to={`/projects/${pid}/meetings`}>Back to meetings</Link></p>
      <h1>Follow-ups</h1>
      <div className="filters">
        <Field label="From" id="fu-from"><input id="fu-from" type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
        <Field label="To" id="fu-to"><input id="fu-to" type="date" value={to} onChange={(e) => setTo(e.target.value)} /></Field>
        <Field label="Assignee" id="fu-assignee">
          <select id="fu-assignee" value={assignee} onChange={(e) => setAssignee(e.target.value)}>
            <option value="">All</option>
            {members.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
          </select>
        </Field>
        <Field label="Status" id="fu-status">
          <select id="fu-status" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All</option>
            <option value="true">Done</option>
            <option value="false">Open</option>
          </select>
        </Field>
      </div>
      {state.loading ? <Spinner /> : state.error || !state.data ? (
        <div><Alert>Failed to load follow-ups</Alert><Button type="button" onClick={state.reload}>Retry</Button></div>
      ) : state.data.length === 0 ? <p className="empty">No follow-ups</p> : (
        <Table rows={state.data} rowKey={(f) => f.id} rowTestId="followup-row" columns={[
          { header: "Meeting", cell: (f) => <Link to={`/projects/${pid}/meetings/${f.meeting.id}`}>{f.meeting.title}</Link> },
          { header: "Meeting date", cell: (f) => f.meeting.held_on },
          { header: "Assignee", cell: (f) => f.assignee.name },
          { header: "Description", cell: (f) => f.description },
          { header: "Due date", cell: (f) => f.due_date },
          { header: "Status", cell: (f) => (f.done ? "Done" : "Open") },
        ]} />
      )}
    </div>
  );
}
