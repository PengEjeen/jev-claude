import type { RouteDef } from "../../shell/router";
import FindingDetail from "./pages/FindingDetail";
import InspectionDetail from "./pages/InspectionDetail";
import InspectionList from "./pages/InspectionList";

export const nav = { label: "Safety", description: "Inspections and findings", to: (pid: number) => `/projects/${pid}/safety` };

const routes: RouteDef[] = [
  { path: "/projects/:pid/safety", element: <InspectionList /> },
  { path: "/projects/:pid/safety/inspections/:iid", element: <InspectionDetail /> },
  { path: "/projects/:pid/safety/findings/:fid", element: <FindingDetail /> },
];
export default routes;
