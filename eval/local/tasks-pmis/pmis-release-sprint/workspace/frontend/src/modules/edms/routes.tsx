import type { RouteDef } from "../../shell/router";
import DocumentDetail from "./pages/DocumentDetail";
import DocumentList from "./pages/DocumentList";

export const nav = { label: "Documents", description: "Upload and download project documents", to: (pid: number) => `/projects/${pid}/documents` };

const routes: RouteDef[] = [
  { path: "/projects/:pid/documents", element: <DocumentList /> },
  { path: "/projects/:pid/documents/:did", element: <DocumentDetail /> },
];
export default routes;
