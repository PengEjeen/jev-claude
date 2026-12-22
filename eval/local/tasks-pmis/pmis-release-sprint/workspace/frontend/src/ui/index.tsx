import type { ButtonHTMLAttributes, ReactNode } from "react";
import type { FetchState } from "./useFetch";

export { useFetch } from "./useFetch";
export type { FetchState } from "./useFetch";

export function Button({ variant = "primary", ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" }) {
  return <button {...rest} className={`btn ${variant === "secondary" ? "secondary" : ""} ${rest.className ?? ""}`} />;
}

export function Spinner() {
  return <p className="spinner" role="status">Loading…</p>;
}

export function Alert({ children, kind = "error" }: { children: ReactNode; kind?: "error" | "success" }) {
  return <p className={`alert ${kind}`} role={kind === "error" ? "alert" : "status"}>{children}</p>;
}

export function Field({ label, id, children }: { label: string; id: string; children: ReactNode }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children}
    </div>
  );
}

export interface Column<T> { header: string; cell: (row: T) => ReactNode }

/** Table of rows; every row gets data-testid={rowTestId} (e.g. "document-row"). */
export function Table<T>({ columns, rows, rowKey, rowTestId = "row" }: { columns: Column<T>[]; rows: T[]; rowKey: (r: T) => number | string; rowTestId?: string }) {
  return (
    <table className="table">
      <thead>
        <tr>{columns.map((c) => <th key={c.header}>{c.header}</th>)}</tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={rowKey(r)} data-testid={rowTestId}>
            {columns.map((c) => <td key={c.header}>{c.cell(r)}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Loading / error / empty handling around a fetched resource. */
export function Async<T>({ state, isEmpty, emptyText = "Nothing here yet.", children }: {
  state: FetchState<T>; isEmpty?: (d: T) => boolean; emptyText?: string; children: (d: T) => ReactNode;
}) {
  if (state.loading) return <Spinner />;
  if (state.error || state.data === null) return <Alert>{state.error || "Failed to load"}</Alert>;
  if (isEmpty?.(state.data)) return <p className="empty">{emptyText}</p>;
  return <>{children(state.data)}</>;
}

export function Card({ children }: { children: ReactNode }) {
  return <section className="card">{children}</section>;
}
