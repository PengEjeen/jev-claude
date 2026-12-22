import { createContext, useContext } from "react";
import type { ReactNode } from "react";

export interface RouteDef { path: string; element: ReactNode }
export type Params = Record<string, string>;

export function navigate(path: string) {
  window.history.pushState({}, "", path);
  window.dispatchEvent(new PopStateEvent("popstate"));
}

export function Link({ to, children, className }: { to: string; children: ReactNode; className?: string }) {
  return (
    <a href={to} className={className} onClick={(e) => { e.preventDefault(); navigate(to); }}>
      {children}
    </a>
  );
}

export function matchPath(pattern: string, path: string): Params | null {
  const a = pattern.split("/").filter(Boolean);
  const b = (path.replace(/\/+$/, "") || "/").split("/").filter(Boolean);
  if (a.length !== b.length) return null;
  const params: Params = {};
  for (let i = 0; i < a.length; i++) {
    if (a[i].startsWith(":")) params[a[i].slice(1)] = decodeURIComponent(b[i]);
    else if (a[i] !== b[i]) return null;
  }
  return params;
}

/** Literal paths win over parameter paths: fewer ":" segments are tried first (stable for ties). */
export function findRoute(routes: RouteDef[], path: string): { route: RouteDef; params: Params } | null {
  const params = (r: RouteDef) => r.path.split("/").filter((s) => s.startsWith(":")).length;
  const sorted = routes.map((r, i) => ({ r, i })).sort((x, y) => params(x.r) - params(y.r) || x.i - y.i);
  for (const { r } of sorted) {
    const p = matchPath(r.path, path);
    if (p) return { route: r, params: p };
  }
  return null;
}

export const ParamsContext = createContext<Params>({});
/** Route parameters of the current page, e.g. useParams().pid (strings). */
export const useParams = () => useContext(ParamsContext);
