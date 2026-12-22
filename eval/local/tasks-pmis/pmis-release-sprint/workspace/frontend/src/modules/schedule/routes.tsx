import type { RouteDef } from "../../shell/router";
import ActivityDetail from "./pages/ActivityDetail";
import ActivityList from "./pages/ActivityList";

export const nav = { label: "Schedule", description: "Activities, dates and progress", to: (pid: number) => `/projects/${pid}/schedule` };

const routes: RouteDef[] = [
  { path: "/projects/:pid/schedule", element: <ActivityList /> },
  { path: "/projects/:pid/schedule/:aid", element: <ActivityDetail /> },
];
export default routes;
