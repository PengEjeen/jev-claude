import { createContext, useContext } from "react";
import type { ReactNode } from "react";
import { Alert, Spinner, useFetch } from "../ui";
import type { Member, Project } from "../types";

export interface ProjectCtx { pid: number; project: Project; members: Member[]; isManager: boolean }
const Ctx = createContext<ProjectCtx | null>(null);

/** The current project (from the route's :pid), its members and the caller's role. Use inside any /projects/:pid/... page. */
export function useProject(): ProjectCtx {
  const v = useContext(Ctx);
  if (!v) throw new Error("useProject must be used under a /projects/:pid route");
  return v;
}

export function ProjectProvider({ pid, children }: { pid: number; children: ReactNode }) {
  const projects = useFetch<Project[]>("/api/projects");
  const members = useFetch<Member[]>(`/api/projects/${pid}/members`);
  if (projects.loading || members.loading) return <Spinner />;
  const project = projects.data?.find((p) => p.id === pid);
  if (projects.error || members.error || !project) return <Alert>Project not found</Alert>;
  return <Ctx.Provider value={{ pid, project, members: members.data ?? [], isManager: project.role === "manager" }}>{children}</Ctx.Provider>;
}
