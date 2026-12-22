import { useEffect, useState } from "react";
import { api } from "./api";
import type { User } from "./types";
import { ProjectProvider } from "./project/useProject";
import { Spinner } from "./ui";
import Login from "./shell/Login";
import ProjectHub from "./shell/ProjectHub";
import Projects from "./shell/Projects";
import Shell from "./shell/Shell";
import { ParamsContext, findRoute, navigate } from "./shell/router";
import type { RouteDef } from "./shell/router";
import edmsRoutes from "./modules/edms/routes";
import meetingsRoutes from "./modules/meetings/routes";
import safetyRoutes from "./modules/safety/routes";
import scheduleRoutes from "./modules/schedule/routes";

export { Link, navigate } from "./shell/router";

const routes: RouteDef[] = [
  { path: "/", element: <Projects /> },
  { path: "/projects/:pid", element: <ProjectHub /> },
  ...edmsRoutes,
  ...scheduleRoutes,
  ...safetyRoutes,
  ...meetingsRoutes,
];

export default function App() {
  const [path, setPath] = useState(window.location.pathname);
  const [user, setUser] = useState<User | null | undefined>(undefined);
  useEffect(() => {
    const on = () => setPath(window.location.pathname);
    window.addEventListener("popstate", on);
    return () => window.removeEventListener("popstate", on);
  }, []);
  const onLogin = path.replace(/\/+$/, "") === "/login";
  useEffect(() => {
    api<User>("/api/auth/me").then(setUser, () => setUser(null));
  }, [onLogin]);
  useEffect(() => {
    if (user === null && !onLogin) navigate("/login");
  }, [user, onLogin]);

  async function logout() {
    await api("/api/auth/logout", { method: "POST" });
    setUser(null);
    navigate("/login");
  }

  const hit = onLogin ? null : findRoute(routes, path);
  const params = hit?.params ?? {};
  let page: React.ReactNode;
  if (onLogin) page = <Login onLogin={(u) => { setUser(u); navigate("/"); }} />;
  else if (user === undefined) page = <Spinner />;
  else if (user === null) page = null;
  else if (!hit) page = <p>Not found</p>;
  else page = params.pid ? <ProjectProvider key={params.pid} pid={+params.pid}>{hit.route.element}</ProjectProvider> : hit.route.element;

  return (
    <ParamsContext.Provider value={params}>
      <Shell user={user ?? null} onLogout={logout}>{page}</Shell>
    </ParamsContext.Provider>
  );
}
