import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderAt } from "../../../testUtils";

const row = (o: object) => ({ line: 2, code: "N-1", name: "New one", start_date: "2026-01-01", end_date: "2026-01-02", progress: 5, action: "create", errors: [], ...o });

async function previewWith(rows: object[], summary: object, extra: Record<string, unknown> = {}) {
  renderAt("/projects/1/schedule", { "POST /api/projects/1/activities/import/preview": { rows, summary }, ...extra });
  await userEvent.click(await screen.findByRole("button", { name: "Import CSV" }));
  await userEvent.upload(screen.getByLabelText("CSV file"), new File(["x"], "a.csv", { type: "text/csv" }));
  await userEvent.click(screen.getByRole("button", { name: "Preview" }));
}

test("clean preview shows rows and summary, then confirm imports and reloads", async () => {
  await previewWith([row({}), row({ line: 3, code: "A-100", action: "update" })], { create: 1, update: 1, error: 0 },
    { "POST /api/projects/1/activities/import": { created: 1, updated: 1 } });
  expect(await screen.findAllByTestId("import-row")).toHaveLength(2);
  expect(screen.getByText("1 new, 1 updates, 0 errors")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Confirm import" }));
  expect(await screen.findByText("Imported 1 created, 1 updated")).toBeInTheDocument();
  expect(screen.queryAllByTestId("import-row")).toHaveLength(0);
});

test("error rows show messages and block confirm", async () => {
  await previewWith([row({ action: "error", errors: ["end_date: must not be before start_date"] })], { create: 0, update: 0, error: 1 });
  expect(await screen.findByText(/end_date: must not be before/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Confirm import" })).toBeDisabled();
});

test("server detail is shown as an alert", async () => {
  await previewWith([], {}, { "POST /api/projects/1/activities/import/preview": new Response(JSON.stringify({ detail: "Manager role required" }), { status: 403 }) });
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Manager role required"));
});
