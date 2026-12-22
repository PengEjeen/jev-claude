import { useEffect, useState } from "react";
import { apiFull, api } from "../api";
import { Link } from "../App";
import { STATUS_LABEL } from "../types";
import type { DocumentSummary, Member, Status } from "../types";

const PAGE_SIZE = 10;

export default function DocumentList({ pid }: { pid: number }) {
  const [docs, setDocs] = useState<DocumentSummary[] | null>(null);
  const [total, setTotal] = useState(0);
  const [failed, setFailed] = useState(false);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [formError, setFormError] = useState("");
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [reviewer, setReviewer] = useState("");
  const [mine, setMine] = useState(false);
  const [page, setPage] = useState(1);
  const [reviewers, setReviewers] = useState<Member[]>([]);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    api<Member[]>(`/api/projects/${pid}/members`).then((ms) => setReviewers(ms.filter((m) => m.role === "reviewer")), () => {});
  }, [pid]);

  // debounce typing
  useEffect(() => {
    const t = setTimeout(() => { setQ(search.trim()); }, 250);
    return () => clearTimeout(t);
  }, [search]);

  useEffect(() => {
    let live = true;
    const p = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
    if (q) p.set("q", q);
    if (status) p.set("status", status);
    if (reviewer) p.set("reviewer_id", reviewer);
    if (mine) p.set("awaiting_my_review", "true");
    setFailed(false);
    setDocs(null);
    apiFull<DocumentSummary[]>(`/api/projects/${pid}/documents?${p}`).then(
      ({ data, headers }) => {
        if (!live) return;
        setDocs(data);
        setTotal(Number(headers.get("X-Total-Count") ?? data.length));
      },
      () => live && setFailed(true),
    );
    return () => { live = false; };
  }, [pid, q, status, reviewer, mine, page, tick]);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api(`/api/projects/${pid}/documents`, { method: "POST", body: { title, body } });
      setTitle("");
      setBody("");
      setFormError("");
      setPage(1);
      setTick((t) => t + 1);
    } catch (err) {
      setFormError((err as Error).message);
    }
  }

  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const filter = (set: (v: any) => void) => (e: React.ChangeEvent<any>) => { set(e.target.type === "checkbox" ? e.target.checked : e.target.value); setPage(1); };

  return (
    <div>
      <h1>Documents</h1>
      <p><Link to={`/projects/${pid}/dashboard`}>Dashboard</Link></p>
      <div className="card filters">
        <div className="field">
          <label htmlFor="f-search">Search</label>
          <input id="f-search" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
        </div>
        <div className="field">
          <label htmlFor="f-status">Status</label>
          <select id="f-status" value={status} onChange={filter(setStatus)}>
            <option value="">All</option>
            {(Object.keys(STATUS_LABEL) as Status[]).map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
          </select>
        </div>
        <div className="field">
          <label htmlFor="f-reviewer">Reviewer</label>
          <select id="f-reviewer" value={reviewer} onChange={filter(setReviewer)}>
            <option value="">All</option>
            {reviewers.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
        </div>
        <label><input type="checkbox" checked={mine} onChange={filter(setMine)} /> Assigned to me</label>
      </div>
      {failed && (
        <p className="error">Failed to load documents <button className="btn secondary" onClick={() => setTick((t) => t + 1)}>Retry</button></p>
      )}
      {!failed && !docs && <p>Loading…</p>}
      {docs && docs.length === 0 && <p>No documents found</p>}
      {docs && docs.length > 0 && (
        <table className="table">
          <thead>
            <tr><th>Number</th><th>Title</th><th>Status</th><th>Author</th><th>Reviewer</th></tr>
          </thead>
          <tbody>
            {docs.map((d) => (
              <tr key={d.id} data-testid="document-row">
                <td>{d.number}</td>
                <td><Link to={`/projects/${pid}/documents/${d.id}`}>{d.title}</Link></td>
                <td>{STATUS_LABEL[d.status]}</td>
                <td>{d.author.name}</td>
                <td>{d.reviewer ? d.reviewer.name : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {docs && (
        <p className="pager">
          <button className="btn secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>{" "}
          <span>Page {page} of {pages}</span>{" "}
          <button className="btn secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>{" "}
          <span>{total} documents</span>
        </p>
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
