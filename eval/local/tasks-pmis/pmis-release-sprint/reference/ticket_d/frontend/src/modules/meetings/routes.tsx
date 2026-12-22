import type { RouteDef } from "../../shell/router";
import FollowupList from "./pages/FollowupList";
import MeetingDetail from "./pages/MeetingDetail";
import MeetingList from "./pages/MeetingList";
import WeeklyReport from "./pages/WeeklyReport";

export const nav = { label: "Meetings", description: "Meeting minutes", to: (pid: number) => `/projects/${pid}/meetings` };

const routes: RouteDef[] = [
  { path: "/projects/:pid/meetings", element: <MeetingList /> },
  { path: "/projects/:pid/meetings/followups", element: <FollowupList /> },
  { path: "/projects/:pid/meetings/weekly", element: <WeeklyReport /> },
  { path: "/projects/:pid/meetings/:mid", element: <MeetingDetail /> },
];
export default routes;
