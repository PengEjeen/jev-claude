import type { ReactNode } from "react";
import { Button } from "../ui";
import type { User } from "../types";
import { navItems } from "./nav";
import { Link, useParams } from "./router";

export default function Shell({ user, onLogout, children }: { user: User | null; onLogout: () => void; children: ReactNode }) {
  const { pid } = useParams();
  return (
    <>
      <header className="app-header">
        <Link to="/">PMIS</Link>
        {user && pid && (
          <nav className="module-nav" aria-label="Modules">
            <Link to={`/projects/${pid}`}>Overview</Link>
            {navItems.map((n) => <Link key={n.label} to={n.to(+pid)}>{n.label}</Link>)}
          </nav>
        )}
        {user && (
          <span>
            {user.name} <Button variant="secondary" onClick={onLogout}>Log out</Button>
          </span>
        )}
      </header>
      <main>{children}</main>
    </>
  );
}
