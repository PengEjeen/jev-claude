import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { alice, renderAt } from "../../../testUtils";

const fu = { id: 5, meeting_id: 2, assignee: alice, description: "Order steel", due_date: "2026-03-10", done: false, done_at: null, created_at: "", updated_at: "" };
const meeting = { id: 2, project_id: 1, title: "Kickoff", held_on: "2026-03-02", body: "", author: alice, created_at: "" };

test("detail lists follow-ups and the checkbox patches done", async () => {
  const calls = renderAt("/projects/1/meetings/2", {
    "GET /api/projects/1/meetings/2": meeting, "GET /api/projects/1/meetings/2/followups": [fu], "PATCH /api/projects/1/followups/5": { ...fu, done: true },
  });
  expect(await screen.findAllByTestId("followup-row")).toHaveLength(1);
  await userEvent.click(screen.getByRole("checkbox", { name: "Done: Order steel" }));
  await waitFor(() => expect(calls).toContain("PATCH /api/projects/1/followups/5"));
});

test("blank description sends nothing", async () => {
  const calls = renderAt("/projects/1/meetings/2", { "GET /api/projects/1/meetings/2": meeting });
  await userEvent.click(await screen.findByRole("button", { name: "Add follow-up" }));
  expect(await screen.findByText("Description is required")).toBeInTheDocument();
  expect(calls.some((c) => c.startsWith("POST"))).toBe(false);
});

test("cross-meeting page shows rows; weekly page shows counts and export link", async () => {
  renderAt("/projects/1/meetings/followups", { "GET /api/projects/1/followups": [{ ...fu, meeting: { id: 2, title: "Kickoff", held_on: "2026-03-02" } }] });
  expect(await screen.findAllByTestId("followup-row")).toHaveLength(1);
});

test("weekly page", async () => {
  renderAt("/projects/1/meetings/weekly", { "GET /api/projects/1/meetings/weekly": { week_start: "2026-03-02", week_end: "2026-03-08", meetings: 2, followups_total: 3, followups_done: 1, followups_open: 2, by_assignee: [] } });
  expect(await screen.findByTestId("count-open")).toHaveTextContent(/^2$/);
  expect(screen.getByRole("link", { name: "Export CSV" })).toHaveAttribute("href", expect.stringContaining("/meetings/weekly/export?week_start="));
});
