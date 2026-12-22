import { useEffect, useState } from "react";
import { api } from "../../../api";
import { useProject } from "../../../project/useProject";
import { Link, useParams } from "../../../shell/router";
import { Alert, Async, Button, Card, Field, useFetch } from "../../../ui";
import type { Activity } from "../types";

function Edit({ a, onSaved }: { a: Activity; onSaved: () => void }) {
  const [progress, setProgress] = useState(String(a.progress));
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  useEffect(() => setProgress(String(a.progress)), [a.progress]);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api(`/api/projects/${a.project_id}/activities/${a.id}`, { method: "PATCH", body: { progress: Number(progress) } });
      setError(""); setSaved(true); onSaved();
    } catch (err) {
      setSaved(false); setError((err as Error).message);
    }
  }
  return (
    <form onSubmit={save}>
      <Field label="Progress (%)" id="act-edit-progress">
        <input id="act-edit-progress" type="number" min={0} max={100} value={progress} onChange={(e) => setProgress(e.target.value)} />
      </Field>
      {error && <Alert>{error}</Alert>}
      {saved && <Alert kind="success">Saved</Alert>}
      <Button type="submit">Save progress</Button>
    </form>
  );
}

export default function ActivityDetail() {
  const { pid } = useProject();
  const { aid } = useParams();
  const state = useFetch<Activity>(`/api/projects/${pid}/activities/${aid}`);
  return (
    <div>
      <p><Link to={`/projects/${pid}/schedule`}>Back to schedule</Link></p>
      <Async state={state}>
        {(a) => (
          <Card>
            <h1>{a.name}</h1>
            <p className="muted">{a.code} · {a.start_date} to {a.end_date} · {a.progress}% complete</p>
            <Edit a={a} onSaved={state.reload} />
          </Card>
        )}
      </Async>
    </div>
  );
}
