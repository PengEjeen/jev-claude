import { useEffect, useState } from "react";
import { api } from "../api";
import type { DocumentDetail as Doc } from "../types";

export default function DocumentDetail({ pid, did }: { pid: number; did: number }) {
  const [doc, setDoc] = useState<Doc | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    api<Doc>(`/api/projects/${pid}/documents/${did}`).then(setDoc, () => setFailed(true));
  }, [pid, did]);
  if (failed) return <p className="error">Failed to load document</p>;
  if (!doc) return <p>Loading…</p>;
  return (
    <article className="card">
      <h1>{doc.title}</h1>
      <p>{doc.number} · by {doc.author.name}</p>
      <p>{doc.body}</p>
    </article>
  );
}
