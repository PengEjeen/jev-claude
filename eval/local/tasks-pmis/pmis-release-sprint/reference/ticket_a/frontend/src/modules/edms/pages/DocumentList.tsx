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
  const [selected, setSelected] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [dlError, setDlError] = useState("");
  const [dlDone, setDlDone] = useState("");

  const toggle = (id: number) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));

  async function downloadSelected() {
    setBusy(true); setDlError(""); setDlDone("");
    try {
      // api() only parses JSON, so the ZIP needs a raw fetch
      const res = await fetch(`/api/projects/${pid}/documents/bulk-download`, {
        method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ document_ids: selected }),
      });
      if (!res.ok) {
        let detail = res.statusText;
        try { detail = (await res.json()).detail ?? detail; } catch { /* non-JSON error body */ }
        throw new Error(detail);
      }
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement("a");
      a.href = url; a.download = `documents-${pid}.zip`;
      a.click();
      URL.revokeObjectURL(url);
      setDlDone(`Downloaded ${selected.length} documents`);
    } catch (err) {
      setDlError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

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
        {(docs) => (<>
          <div>
            <label><input type="checkbox" aria-label="Select all" checked={selected.length === docs.length}
              onChange={(e) => setSelected(e.target.checked ? docs.map((d) => d.id) : [])} /> Select all</label>{" "}
            <span>{selected.length} selected</span>{" "}
            <Button type="button" disabled={selected.length === 0 || busy} onClick={downloadSelected}>
              {busy ? "Preparing…" : `Download selected (${selected.length})`}
            </Button>
          </div>
          {dlError && <Alert>{dlError}</Alert>}
          {dlDone && <Alert kind="success">{dlDone}</Alert>}
          <Table rows={docs} rowKey={(d) => d.id} rowTestId="document-row" columns={[
            { header: "Select", cell: (d) => <input type="checkbox" aria-label={`Select ${d.number}`} checked={selected.includes(d.id)} onChange={() => toggle(d.id)} /> },
            { header: "Number", cell: (d) => d.number },
            { header: "Title", cell: (d) => <Link to={`/projects/${pid}/documents/${d.id}`}>{d.title}</Link> },
            { header: "File", cell: (d) => <a href={`/api/projects/${pid}/documents/${d.id}/download`}>{d.original_name}</a> },
            { header: "Author", cell: (d) => d.author.name },
          ]} />
        </>)}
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
