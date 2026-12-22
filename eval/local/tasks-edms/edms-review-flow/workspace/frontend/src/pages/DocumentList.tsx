import { useEffect, useState } from "react";
import { api } from "../api";
import { Link } from "../App";
import type { DocumentSummary } from "../types";

export default function DocumentList({ pid }: { pid: number }) {
  const [docs, setDocs] = useState<DocumentSummary[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [formError, setFormError] = useState("");

  function load() {
    setFailed(false);
    api<DocumentSummary[]>(`/api/projects/${pid}/documents`).then(setDocs, () => setFailed(true));
  }
  useEffect(load, [pid]);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api(`/api/projects/${pid}/documents`, { method: "POST", body: { title, body } });
      setTitle("");
      setBody("");
      setFormError("");
      load();
    } catch (err) {
      setFormError((err as Error).message);
    }
  }

  return (
    <div>
      <h1>Documents</h1>
      {failed && <p className="error">Failed to load documents</p>}
      {!failed && !docs && <p>Loading…</p>}
      {docs && (
        <table className="table">
          <thead>
            <tr><th>Number</th><th>Title</th><th>Author</th></tr>
          </thead>
          <tbody>
            {docs.map((d) => (
              <tr key={d.id} data-testid="document-row">
                <td>{d.number}</td>
                <td><Link to={`/projects/${pid}/documents/${d.id}`}>{d.title}</Link></td>
                <td>{d.author.name}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <form className="card" onSubmit={create}>
        <div className="field">
          <label htmlFor="doc-title">Title</label>
          <input id="doc-title" value={title} onChange={(e) => setTitle(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="doc-body">Body</label>
          <textarea id="doc-body" value={body} onChange={(e) => setBody(e.target.value)} />
        </div>
        {formError && <p className="error" role="alert">{formError}</p>}
        <button className="btn" type="submit">Create document</button>
      </form>
    </div>
  );
}
