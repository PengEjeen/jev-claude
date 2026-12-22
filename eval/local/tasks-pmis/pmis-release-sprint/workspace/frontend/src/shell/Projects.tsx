import { Async, Table, useFetch } from "../ui";
import type { Project } from "../types";
import { Link } from "./router";

export default function Projects() {
  const state = useFetch<Project[]>("/api/projects");
  return (
    <div>
      <h1>Projects</h1>
      <Async state={state} isEmpty={(p) => p.length === 0} emptyText="You are not a member of any project.">
        {(projects) => (
          <Table rows={projects} rowKey={(p) => p.id} rowTestId="project-row"
            columns={[{ header: "Project", cell: (p) => <Link to={`/projects/${p.id}`}>{p.name}</Link> }, { header: "Role", cell: (p) => p.role }]} />
        )}
      </Async>
    </div>
  );
}
