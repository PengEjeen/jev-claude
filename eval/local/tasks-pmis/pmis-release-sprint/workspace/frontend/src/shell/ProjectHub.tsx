import { useProject } from "../project/useProject";
import { navItems } from "./nav";
import { Link } from "./router";

export default function ProjectHub() {
  const { pid, project } = useProject();
  return (
    <div>
      <h1>{project.name}</h1>
      <p className="muted">Your role: {project.role}</p>
      <div className="hub">
        {navItems.map((n) => (
          <Link key={n.label} to={n.to(pid)} className="card hub-card">
            <strong>{n.label}</strong>
            <span>{n.description}</span>
          </Link>
        ))}
      </div>
    </div>
  );
}
