import { useState } from "react";
import { api } from "../../../api";
import { useProject } from "../../../project/useProject";
import { Link, useParams } from "../../../shell/router";
import { Alert, Async, Button, Card, Field, Table, useFetch } from "../../../ui";
import type { Finding, Inspection, Severity } from "../types";

export default function InspectionDetail() {
  const { pid } = useProject();
  const { iid } = useParams();
  const inspection = useFetch<Inspection>(`/api/projects/${pid}/inspections/${iid}`);
  const findings = useFetch<Finding[]>(`/api/projects/${pid}/findings?inspection_id=${iid}`);
  const [description, setDescription] = useState("");
  const [severity, setSeverity] = useState<Severity>("medium");
  const [error, setError] = useState("");

  async function add(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api(`/api/projects/${pid}/findings`, { method: "POST", body: { inspection_id: Number(iid), description, severity } });
      setDescription(""); setError("");
      findings.reload();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div>
      <p><Link to={`/projects/${pid}/safety`}>Back to safety</Link></p>
      <Async state={inspection}>
        {(i) => (
          <Card>
            <h1>{i.title}</h1>
            <p className="muted">{i.inspected_on} · inspector {i.inspector.name}</p>
          </Card>
        )}
      </Async>
      <h2>Findings</h2>
      <Async state={findings} isEmpty={(f) => f.length === 0} emptyText="No findings recorded.">
        {(rows) => (
          <Table rows={rows} rowKey={(f) => f.id} rowTestId="finding-row" columns={[
            { header: "Number", cell: (f) => <Link to={`/projects/${pid}/safety/findings/${f.id}`}>{f.number}</Link> },
            { header: "Description", cell: (f) => f.description },
            { header: "Severity", cell: (f) => <span className={`badge ${f.severity}`}>{f.severity}</span> },
          ]} />
        )}
      </Async>
      <form onSubmit={add}>
        <Card>
          <h2>Add finding</h2>
          <Field label="Description" id="fnd-desc"><textarea id="fnd-desc" value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
          <Field label="Severity" id="fnd-sev">
            <select id="fnd-sev" value={severity} onChange={(e) => setSeverity(e.target.value as Severity)}>
              <option value="low">low</option><option value="medium">medium</option><option value="high">high</option>
            </select>
          </Field>
          {error && <Alert>{error}</Alert>}
          <Button type="submit">Add finding</Button>
        </Card>
      </form>
    </div>
  );
}
