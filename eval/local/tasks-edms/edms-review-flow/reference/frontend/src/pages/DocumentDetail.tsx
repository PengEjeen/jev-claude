import { useEffect, useState } from "react";
import { api } from "../api";
import { STATUS_LABEL } from "../types";
import type { DocumentDetail as Doc, HistoryItem, Member, User } from "../types";

export default function DocumentDetail({ pid, did }: { pid: number; did: number }) {
  const [doc, setDoc] = useState<Doc | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [me, setMe] = useState<User | null>(null);
  const [reviewers, setReviewers] = useState<Member[]>([]);
  const [reviewerId, setReviewerId] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [failed, setFailed] = useState(false);
  const base = `/api/projects/${pid}/documents/${did}`;

  function load() {
    return Promise.all([api<Doc>(base), api<HistoryItem[]>(`${base}/history`)]).then(([d, h]) => { setDoc(d); setHistory(h); });
  }
  useEffect(() => {
    load().catch(() => setFailed(true));
    api<User>("/api/auth/me").then(setMe, () => {});
    api<Member[]>(`/api/projects/${pid}/members`).then(setReviewers, () => {});
  }, [pid, did]);

  async function act(path: string, body: unknown) {
    setError("");
    try {
      await api(`${base}/${path}`, { method: "POST", body });
      setReason("");
      await load();
    } catch (err) {
      setError((err as Error).message);
    }
  }
  function reject() {
    if (!reason.trim()) return setError("Reason is required");
    act("reject", { reason });
  }

  function request() {
    if (!reviewerId) return setError("Select a reviewer");
    act("request-review", { reviewer_id: Number(reviewerId) });
  }

  if (failed) return <p className="error">Failed to load document</p>;
  if (!doc) return <p>Loading…</p>;
  const isAuthor = me?.id === doc.author.id;
  const isReviewer = !!me && doc.reviewer?.id === me.id;
  const canRequest = isAuthor && (doc.status === "draft" || doc.status === "rejected");
  const options = reviewers.filter((m) => m.role === "reviewer" && m.id !== me?.id);

  return (
    <article className="card">
      <h1>{doc.title}</h1>
      <p>{doc.number} · by {doc.author.name}</p>
      <p>Status: <strong data-testid="doc-status">{STATUS_LABEL[doc.status]}</strong> · Reviewer: {doc.reviewer ? doc.reviewer.name : "—"}</p>
      <p>{doc.body}</p>

      <div className="field">
        <label htmlFor="d-reviewer">Reviewer</label>
        <select id="d-reviewer" value={reviewerId} onChange={(e) => setReviewerId(e.target.value)}>
          <option value="">Select reviewer</option>
          {options.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
        </select>
      </div>
      <div className="field">
        <label htmlFor="d-reason">Reason</label>
        <textarea id="d-reason" value={reason} onChange={(e) => setReason(e.target.value)} />
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <p>
        <button className="btn" disabled={!canRequest} onClick={request}>Request review</button>{" "}
        <button className="btn" disabled={!(isReviewer && doc.status === "in_review")} onClick={() => act("approve", { comment: reason })}>Approve</button>{" "}
        <button className="btn secondary" disabled={!(isReviewer && doc.status === "in_review")} onClick={reject}>Reject</button>
      </p>

      <h2>Review history</h2>
      {history.length === 0 && <p>No history yet</p>}
      <ul>
        {history.map((h) => (
          <li key={h.id} data-testid="history-item">
            {h.actor.name}: {STATUS_LABEL[h.from_status]} → {STATUS_LABEL[h.to_status]}{h.reason && ` — ${h.reason}`}
          </li>
        ))}
      </ul>
    </article>
  );
}
