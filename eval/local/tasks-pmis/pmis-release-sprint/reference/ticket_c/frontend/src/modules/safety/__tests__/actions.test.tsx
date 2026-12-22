import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { alice, renderAt } from "../../../testUtils";

const finding = { id: 9, project_id: 1, inspection_id: 5, number: "FND-0001", description: "Loose cable", severity: "low", created_at: "" };
const action = { id: 1, finding_id: 9, assignee: alice, due_date: "2020-01-01", status: "open", completion_note: "", completed_at: null, overdue: true, created_at: "", updated_at: "", finding };
const summary = { total: 1, open: 1, in_progress: 0, done: 0, overdue: 1, by_assignee: [] };

test("finding page shows the action status and history", async () => {
  renderAt("/projects/1/safety/findings/9", {
    "GET /api/projects/1/findings/9": finding, "GET /api/projects/1/corrective-actions": [action],
    "GET /api/projects/1/findings/9/action/history": [{ id: 1, actor: alice, from_status: null, to_status: "open", note: "", created_at: "" }],
  });
  expect(await screen.findByText("Open")).toBeInTheDocument();
  expect(screen.getAllByTestId("history-item")).toHaveLength(1);
});

test("completing without a note shows the error and sends nothing", async () => {
  const calls = renderAt("/projects/1/safety/findings/9", { "GET /api/projects/1/findings/9": finding, "GET /api/projects/1/corrective-actions": [action] });
  await screen.findByText("Open");
  await userEvent.click(await screen.findByRole("button", { name: "Complete" }));
  expect(await screen.findByText("Note is required")).toBeInTheDocument();
  expect(calls.filter((c) => c.startsWith("POST"))).toHaveLength(0);
});

test("board shows counts and rows", async () => {
  renderAt("/projects/1/safety/actions", { "GET /api/projects/1/corrective-actions": [action], "GET /api/projects/1/corrective-actions/summary": summary });
  expect(await screen.findAllByTestId("action-row")).toHaveLength(1);
  expect(screen.getByTestId("count-total")).toHaveTextContent(/^1$/);
});
