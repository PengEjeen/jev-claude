import { useState } from "react";
import { api } from "../../../api";
import { Alert, Button, Card, Field, Table } from "../../../ui";
import type { ImportPreview, ImportRow } from "../types";

const STATUS = { create: "New", update: "Update", error: "Error" };

export default function ImportPanel({ pid, onImported }: { pid: number; onImported: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);

  const form = () => { const fd = new FormData(); fd.append("file", file as File); return fd; };

  async function runPreview() {
    if (!file) { setError("Choose a CSV file first"); return; }
    setBusy(true); setError(""); setDone(""); setPreview(null);
    try {
      setPreview(await api<ImportPreview>(`/api/projects/${pid}/activities/import/preview`, { method: "POST", body: form() }));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    setBusy(true); setError("");
    try {
      const r = await api<{ created: number; updated: number }>(`/api/projects/${pid}/activities/import`, { method: "POST", body: form() });
      setPreview(null); setFile(null);
      setDone(`Imported ${r.created} created, ${r.updated} updated`);
      onImported();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const s = preview?.summary;
  return (
    <Card>
      <h2>Import activities</h2>
      <Field label="CSV file" id="import-file">
        <input id="import-file" type="file" accept=".csv,text/csv" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setPreview(null); setDone(""); setError(""); }} />
      </Field>
      <Button type="button" variant="secondary" disabled={busy} onClick={runPreview}>Preview</Button>
      {error && <Alert>{error}</Alert>}
      {done && <Alert kind="success">{done}</Alert>}
      {preview && s && (
        <>
          <p>{`${s.create} new, ${s.update} updates, ${s.error} errors`}</p>
          <Table<ImportRow> rows={preview.rows} rowKey={(r) => r.line} rowTestId="import-row" columns={[
            { header: "Line", cell: (r) => r.line },
            { header: "Code", cell: (r) => r.code },
            { header: "Name", cell: (r) => r.name },
            { header: "Status", cell: (r) => STATUS[r.action] },
            { header: "Messages", cell: (r) => <ul>{r.errors.map((m, i) => <li key={i}>{m}</li>)}</ul> },
          ]} />
        </>
      )}
      <Button type="button" disabled={busy || !preview || s!.error > 0 || preview.rows.length === 0} onClick={confirm}>Confirm import</Button>
    </Card>
  );
}
