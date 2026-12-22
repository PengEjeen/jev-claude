import { useState } from "react";
import { api } from "../../../api";
import { useProject } from "../../../project/useProject";
import { Link } from "../../../shell/router";
import { Alert, Async, Button, Card, Field, Table, useFetch } from "../../../ui";
import type { Inspection } from "../types";

export default function InspectionList() {
  const { pid } = useProject();
  const state = useFetch<Inspection[]>(`/api/projects/${pid}/inspections`);
  const [title, setTitle] = useState("");
  const [day, setDay] = useState("");
  const [error, setError] = useState("");

  async function create(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api(`/api/projects/${pid}/inspections`, { method: "POST", body: { title, inspected_on: day } });
      setTitle(""); setDay(""); setError("");
      state.reload();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div>
      <h1>Safety</h1>
      <p><Link to={`/projects/${pid}/safety/actions`}>Corrective actions</Link></p>
      <h2>Inspections</h2>
      <Async state={state} isEmpty={(i) => i.length === 0} emptyText="No inspections yet.">
        {(rows) => (
          <Table rows={rows} rowKey={(i) => i.id} rowTestId="inspection-row" columns={[
            { header: "Title", cell: (i) => <Link to={`/projects/${pid}/safety/inspections/${i.id}`}>{i.title}</Link> },
            { header: "Date", cell: (i) => i.inspected_on },
            { header: "Inspector", cell: (i) => i.inspector.name },
          ]} />
        )}
      </Async>
      <form onSubmit={create}>
        <Card>
          <h2>New inspection</h2>
          <Field label="Title" id="ins-title"><input id="ins-title" value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
          <Field label="Inspection date" id="ins-date"><input id="ins-date" type="date" value={day} onChange={(e) => setDay(e.target.value)} /></Field>
          {error && <Alert>{error}</Alert>}
          <Button type="submit">Create inspection</Button>
        </Card>
      </form>
    </div>
  );
}
