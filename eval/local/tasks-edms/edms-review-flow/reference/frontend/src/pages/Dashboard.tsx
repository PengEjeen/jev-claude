import { useEffect, useState } from "react";
import { api } from "../api";
import { Link } from "../App";
import type { Dashboard } from "../types";

const ITEMS: [keyof Dashboard, string][] = [
  ["total", "Total"], ["draft", "Draft"], ["in_review", "In review"], ["approved", "Approved"],
  ["rejected", "Rejected"], ["awaiting_my_review", "Awaiting my review"],
];

export default function DashboardPage({ pid }: { pid: number }) {
  const [data, setData] = useState<Dashboard | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    setData(null);
    setFailed(false);
    api<Dashboard>(`/api/projects/${pid}/dashboard`).then(setData, () => setFailed(true));
  }, [pid]);
  return (
    <div>
      <h1>Dashboard</h1>
      <p><Link to={`/projects/${pid}`}>Documents</Link></p>
      {failed && <p className="error">Failed to load dashboard</p>}
      {!failed && !data && <p>Loading…</p>}
      {data && (
        <div className="stats">
          {ITEMS.map(([k, label]) => (
            <div className="card" key={k}>
              <div>{label}</div>
              <strong data-testid={`count-${k}`}>{data[k]}</strong>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
