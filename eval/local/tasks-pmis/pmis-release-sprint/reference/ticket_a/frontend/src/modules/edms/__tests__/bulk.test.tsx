import { fireEvent, screen, waitFor } from "@testing-library/react";
import { alice, renderAt } from "../../../testUtils";

const docs = [1, 2].map((i) => ({ id: i, number: `DOC-000${i}`, title: `T${i}`, original_name: `f${i}.txt`, author: alice, created_at: "", updated_at: "" }));

test("select all enables the bulk download button", async () => {
  renderAt("/projects/1/documents", { "GET /api/projects/1/documents": docs });
  await screen.findAllByTestId("document-row");
  expect(screen.getByRole("button", { name: "Download selected (0)" })).toBeDisabled();
  fireEvent.click(screen.getByLabelText("Select all"));
  expect(screen.getByText("2 selected")).toBeInTheDocument();
  fireEvent.click(screen.getByLabelText("Select DOC-0001"));
  expect(screen.getByRole("button", { name: "Download selected (1)" })).toBeEnabled();
});

test("download failure shows the server detail and keeps the selection", async () => {
  renderAt("/projects/1/documents", {
    "GET /api/projects/1/documents": docs,
    "POST /api/projects/1/documents/bulk-download": new Response(JSON.stringify({ detail: "File of DOC-0001 is missing" }), { status: 409 }),
  });
  await screen.findAllByTestId("document-row");
  fireEvent.click(screen.getByLabelText("Select DOC-0001"));
  fireEvent.click(screen.getByRole("button", { name: "Download selected (1)" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("File of DOC-0001 is missing");
  await waitFor(() => expect(screen.getByLabelText("Select DOC-0001")).toBeChecked());
});
