import type { RouteDef } from "../../shell/router";
import MeetingDetail from "./pages/MeetingDetail";
import MeetingList from "./pages/MeetingList";

export const nav = { label: "Meetings", description: "Meeting minutes", to: (pid: number) => `/projects/${pid}/meetings` };

const routes: RouteDef[] = [
  { path: "/projects/:pid/meetings", element: <MeetingList /> },
  { path: "/projects/:pid/meetings/:mid", element: <MeetingDetail /> },
];
export default routes;
