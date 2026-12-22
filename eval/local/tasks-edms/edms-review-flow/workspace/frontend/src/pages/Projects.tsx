import { useEffect, useState } from "react";
import { api } from "../api";
import { Link } from "../App";
import type { Project } from "../types";

export default function Projects() {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    api<Project[]>("/api/projects").then(setProjects, () => setFailed(true));
  }, []);
  if (failed) return <p className="error">Failed to load projects</p>;
  if (!projects) return <p>Loading…</p>;
  return (
    <div>
      <h1>Projects</h1>
      <ul>
        {projects.map((p) => (
          <li key={p.id}>
            <Link to={`/projects/${p.id}`}>{p.name}</Link> ({p.role})
          </li>
        ))}
      </ul>
    </div>
  );
}
