import { useState } from "react";
import { api } from "../../../api";
import { useProject } from "../../../project/useProject";
import { Link } from "../../../shell/router";
import { Alert, Async, Button, Card, Field, Table, useFetch } from "../../../ui";
import type { DocumentSummary } from "../types";

export default function DocumentList() {
  const { pid } = useProject();
  const state = useFetch<DocumentSummary[]>(`/api/projects/${pid}/documents`);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [formKey, setFormKey] = useState(0);
  const [error, setError] = useState("");

  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return setError("Choose a file to upload");
    const form = new FormData();
    form.append("title", title);
    form.append("body", body);
    form.append("file", file);
    try {
      await api(`/api/projects/${pid}/documents`, { method: "POST", body: form });
      setTitle(""); setBody(""); setFile(null); setError("");
      setFormKey((k) => k + 1); // resets the file input
      state.reload();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div>
      <h1>Documents</h1>
      <Async state={state} isEmpty={(d) => d.length === 0} emptyText="No documents yet.">
        {(docs) => (
          <Table rows={docs} rowKey={(d) => d.id} rowTestId="document-row" columns={[
            { header: "Number", cell: (d) => d.number },
            { header: "Title", cell: (d) => <Link to={`/projects/${pid}/documents/${d.id}`}>{d.title}</Link> },
            { header: "File", cell: (d) => <a href={`/api/projects/${pid}/documents/${d.id}/download`}>{d.original_name}</a> },
            { header: "Author", cell: (d) => d.author.name },
          ]} />
        )}
      </Async>
      <form onSubmit={create}>
        <Card>
          <h2>Upload document</h2>
          <Field label="Title" id="doc-title"><input id="doc-title" value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
          <Field label="Body" id="doc-body"><textarea id="doc-body" value={body} onChange={(e) => setBody(e.target.value)} /></Field>
          <Field label="File" id="doc-file"><input key={formKey} id="doc-file" type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></Field>
          {error && <Alert>{error}</Alert>}
          <Button type="submit">Create document</Button>
        </Card>
      </form>
    </div>
  );
}
