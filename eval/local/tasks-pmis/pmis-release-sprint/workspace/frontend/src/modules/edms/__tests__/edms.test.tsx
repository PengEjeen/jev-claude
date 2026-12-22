import { screen } from "@testing-library/react";
import { alice, renderAt } from "../../../testUtils";

const doc = { id: 7, number: "DOC-0001", title: "Launch plan", original_name: "plan.txt", author: alice, created_at: "", updated_at: "" };

test("document list renders rows, download link and upload form", async () => {
  renderAt("/projects/1/documents", { "GET /api/projects/1/documents": [doc, { ...doc, id: 8, number: "DOC-0002" }] });
  expect(await screen.findAllByTestId("document-row")).toHaveLength(2);
  expect(screen.getAllByRole("link", { name: "plan.txt" })[0]).toHaveAttribute("href", "/api/projects/1/documents/7/download");
  expect(screen.getByRole("heading", { level: 1, name: "Documents" })).toBeInTheDocument();
  expect(screen.getByLabelText("File")).toBeInTheDocument();
});

test("document list shows an empty state", async () => {
  renderAt("/projects/1/documents");
  expect(await screen.findByText("No documents yet.")).toBeInTheDocument();
});

test("document detail has a download link", async () => {
  renderAt("/projects/1/documents/7", { "GET /api/projects/1/documents/7": { ...doc, project_id: 1, body: "Hello body" } });
  expect(await screen.findByText("Hello body")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Download plan.txt/ })).toHaveAttribute("href", "/api/projects/1/documents/7/download");
});

test("document list shows an error state", async () => {
  renderAt("/projects/1/documents", { "GET /api/projects/1/documents": new Response(JSON.stringify({ detail: "Boom" }), { status: 500 }) });
  expect(await screen.findByText("Boom")).toBeInTheDocument();
});
