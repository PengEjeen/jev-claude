import { useEffect, useState } from "react";
import { api } from "./api";
import type { User } from "./types";
import Login from "./pages/Login";
import Projects from "./pages/Projects";
import DocumentList from "./pages/DocumentList";
import DocumentDetail from "./pages/DocumentDetail";
import DashboardPage from "./pages/Dashboard";

export function navigate(path: string) {
  window.history.pushState({}, "", path);
  window.dispatchEvent(new PopStateEvent("popstate"));
}

export function Link({ to, children }: { to: string; children: React.ReactNode }) {
  return (
    <a href={to} onClick={(e) => { e.preventDefault(); navigate(to); }}>
      {children}
    </a>
  );
}

function match(path: string): { name: string; pid?: number; did?: number } {
  const p = path.replace(/\/+$/, "") || "/";
  let m: RegExpMatchArray | null;
  if (p === "/login") return { name: "login" };
  if (p === "/") return { name: "projects" };
  if ((m = p.match(/^\/projects\/(\d+)$/))) return { name: "documents", pid: +m[1] };
  if ((m = p.match(/^\/projects\/(\d+)\/dashboard$/))) return { name: "dashboard", pid: +m[1] };
  if ((m = p.match(/^\/projects\/(\d+)\/documents\/(\d+)$/))) return { name: "detail", pid: +m[1], did: +m[2] };
  return { name: "notfound" };
}

export default function App() {
  const [path, setPath] = useState(window.location.pathname);
  const [user, setUser] = useState<User | null | undefined>(undefined);
  useEffect(() => {
    const on = () => setPath(window.location.pathname);
    window.addEventListener("popstate", on);
    return () => window.removeEventListener("popstate", on);
  }, []);
  useEffect(() => {
    api<User>("/api/auth/me").then(setUser, () => setUser(null));
  }, [path === "/login"]);
  const route = match(path);
  useEffect(() => {
    if (user === null && route.name !== "login") navigate("/login");
  }, [user, route.name]);

  async function logout() {
    await api("/api/auth/logout", { method: "POST" });
    setUser(null);
    navigate("/login");
  }

  let page: React.ReactNode;
  if (route.name === "login") page = <Login onLogin={(u) => { setUser(u); navigate("/"); }} />;
  else if (user === undefined) page = <p>Loading…</p>;
  else if (user === null) page = null;
  else if (route.name === "projects") page = <Projects />;
  else if (route.name === "documents") page = <DocumentList pid={route.pid!} />;
  else if (route.name === "detail") page = <DocumentDetail pid={route.pid!} did={route.did!} />;
  else if (route.name === "dashboard") page = <DashboardPage pid={route.pid!} />;
  else page = <p>Not found</p>;

  return (
    <>
      <header className="app-header">
        <Link to="/">EDMS</Link>
        {user && (
          <span>
            {user.name} <button className="btn secondary" onClick={logout}>Log out</button>
          </span>
        )}
      </header>
      <main>{page}</main>
    </>
  );
}
