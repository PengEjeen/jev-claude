import { useState } from "react";
import { api } from "../../../api";
import { useProject } from "../../../project/useProject";
import { Link, useParams } from "../../../shell/router";
import { Alert, Async, Button, Card, Field, Table, useFetch } from "../../../ui";
import type { Followup, Meeting } from "../types";

export default function MeetingDetail() {
  const { pid, members } = useProject();
  const { mid } = useParams();
  const state = useFetch<Meeting>(`/api/projects/${pid}/meetings/${mid}`);
  const followups = useFetch<Followup[]>(`/api/projects/${pid}/meetings/${mid}/followups`);
  const [assignee, setAssignee] = useState("");
  const [description, setDescription] = useState("");
  const [due, setDue] = useState("");
  const [error, setError] = useState("");

  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (!description.trim()) { setError("Description is required"); return; }
    try {
      await api(`/api/projects/${pid}/meetings/${mid}/followups`, {
        method: "POST", body: { assignee_id: Number(assignee || members[0]?.id), description, due_date: due },
      });
      setDescription(""); setDue(""); setError("");
      followups.reload();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function toggle(f: Followup) {
    try {
      await api(`/api/projects/${pid}/followups/${f.id}`, { method: "PATCH", body: { done: !f.done } });
      setError("");
    } catch (err) {
      setError((err as Error).message);
    }
    followups.reload();
  }

  return (
    <div>
      <p><Link to={`/projects/${pid}/meetings`}>Back to meetings</Link></p>
      <Async state={state}>
        {(m) => (
          <Card>
            <h1>{m.title}</h1>
            <p className="muted">{m.held_on} · recorded by {m.author.name}</p>
            <p className="minutes">{m.body}</p>
          </Card>
        )}
      </Async>
      <Card>
        <h2>Follow-ups</h2>
        <Async state={followups} isEmpty={(r) => r.length === 0} emptyText="No follow-ups yet.">
          {(rows) => (
            <Table rows={rows} rowKey={(f) => f.id} rowTestId="followup-row" columns={[
              { header: "Done", cell: (f) => <input type="checkbox" aria-label={`Done: ${f.description}`} checked={f.done} onChange={() => toggle(f)} /> },
              { header: "Assignee", cell: (f) => f.assignee.name },
              { header: "Description", cell: (f) => f.description },
              { header: "Due date", cell: (f) => f.due_date },
            ]} />
          )}
        </Async>
      </Card>
      <form onSubmit={add}>
        <Card>
          <h2>New follow-up</h2>
          <Field label="Assignee" id="fu-assignee">
            <select id="fu-assignee" value={assignee} onChange={(e) => setAssignee(e.target.value)}>
              {members.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
            </select>
          </Field>
          <Field label="Description" id="fu-desc"><input id="fu-desc" value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
          <Field label="Due date" id="fu-due"><input id="fu-due" type="date" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
          {error && <Alert>{error}</Alert>}
          <Button type="submit">Add follow-up</Button>
        </Card>
      </form>
    </div>
  );
}
