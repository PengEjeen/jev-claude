import { render } from "@testing-library/react";
import App from "./App";

export const alice = { id: 1, username: "alice", name: "Alice" };

/** Stub fetch with `"METHOD /path": body` routes (query strings ignored). Unlisted GETs answer []; unlisted writes 401. */
export function stubFetch(routes: Record<string, unknown>) {
  const calls: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${url.split("?")[0]}`;
    calls.push(key);
    if (key in routes) {
      const v = routes[key];
      return v instanceof Response ? v : new Response(JSON.stringify(v), { status: 200 });
    }
    if (key.startsWith("GET ") && key !== "GET /api/auth/me") return new Response("[]", { status: 200 });
    return new Response(JSON.stringify({ detail: "Not authenticated" }), { status: 401 });
  }));
  return calls;
}

export const projectRoutes = {
  "GET /api/auth/me": alice,
  "GET /api/projects": [{ id: 1, name: "Apollo", role: "manager" }],
  "GET /api/projects/1/members": [{ ...alice, role: "manager" }],
};

/** Render the whole app at `path` with the base project routes plus `routes`. */
export function renderAt(path: string, routes: Record<string, unknown> = {}) {
  const calls = stubFetch({ ...projectRoutes, ...routes });
  window.history.pushState({}, "", path);
  render(<App />);
  return calls;
}

afterEach(() => vi.unstubAllGlobals());
