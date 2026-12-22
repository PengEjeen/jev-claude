import { useState } from "react";
import { api } from "../../../api";
import { useProject } from "../../../project/useProject";
import { Link } from "../../../shell/router";
import { Alert, Async, Button, Card, Field, Table, useFetch } from "../../../ui";
import type { Activity } from "../types";
import ImportPanel from "./ImportPanel";

const blank = { code: "", name: "", start_date: "", end_date: "", progress: "0" };

export default function ActivityList() {
  const { pid } = useProject();
  const state = useFetch<Activity[]>(`/api/projects/${pid}/activities`);
  const [form, setForm] = useState(blank);
  const [error, setError] = useState("");
  const [importing, setImporting] = useState(false);
  const set = (k: keyof typeof blank) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value });

  async function create(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api(`/api/projects/${pid}/activities`, { method: "POST", body: { ...form, progress: Number(form.progress) } });
      setForm(blank); setError("");
      state.reload();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div>
      <h1>Schedule</h1>
      <Button type="button" variant="secondary" onClick={() => setImporting(true)}>Import CSV</Button>
      {importing && <ImportPanel pid={pid} onImported={state.reload} />}
      <Async state={state} isEmpty={(a) => a.length === 0} emptyText="No activities yet.">
        {(rows) => (
          <Table rows={rows} rowKey={(a) => a.id} rowTestId="activity-row" columns={[
            { header: "Code", cell: (a) => a.code },
            { header: "Name", cell: (a) => <Link to={`/projects/${pid}/schedule/${a.id}`}>{a.name}</Link> },
            { header: "Start", cell: (a) => a.start_date },
            { header: "End", cell: (a) => a.end_date },
            { header: "Progress", cell: (a) => `${a.progress}%` },
          ]} />
        )}
      </Async>
      <form onSubmit={create}>
        <Card>
          <h2>New activity</h2>
          <Field label="Code" id="act-code"><input id="act-code" value={form.code} onChange={set("code")} /></Field>
          <Field label="Name" id="act-name"><input id="act-name" value={form.name} onChange={set("name")} /></Field>
          <Field label="Start date" id="act-start"><input id="act-start" type="date" value={form.start_date} onChange={set("start_date")} /></Field>
          <Field label="End date" id="act-end"><input id="act-end" type="date" value={form.end_date} onChange={set("end_date")} /></Field>
          <Field label="Progress (%)" id="act-progress"><input id="act-progress" type="number" min={0} max={100} value={form.progress} onChange={set("progress")} /></Field>
          {error && <Alert>{error}</Alert>}
          <Button type="submit">Create activity</Button>
        </Card>
      </form>
    </div>
  );
}
