import { screen } from "@testing-library/react";
import { renderAt } from "../../../testUtils";

const act = { id: 3, project_id: 1, code: "A-100", name: "Site mobilization", start_date: "2026-03-02", end_date: "2026-03-20", progress: 40 };

test("activity list renders rows and form", async () => {
  renderAt("/projects/1/schedule", { "GET /api/projects/1/activities": [act, { ...act, id: 4, code: "A-200" }] });
  expect(await screen.findAllByTestId("activity-row")).toHaveLength(2);
  expect(screen.getByRole("heading", { level: 1, name: "Schedule" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Create activity" })).toBeInTheDocument();
});

test("activity detail renders", async () => {
  renderAt("/projects/1/schedule/3", { "GET /api/projects/1/activities/3": act });
  expect(await screen.findByText(/A-100 · 2026-03-02 to 2026-03-20 · 40% complete/)).toBeInTheDocument();
});
