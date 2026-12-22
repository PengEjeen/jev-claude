import { screen } from "@testing-library/react";
import { alice, renderAt } from "../../../testUtils";

const ins = { id: 5, project_id: 1, title: "Site walk", inspected_on: "2026-03-06", inspector: alice, created_at: "" };
const fnd = { id: 9, project_id: 1, inspection_id: 5, number: "FND-0001", description: "Loose cable", severity: "low", created_at: "" };

test("inspection list renders", async () => {
  renderAt("/projects/1/safety", { "GET /api/projects/1/inspections": [ins] });
  expect(await screen.findAllByTestId("inspection-row")).toHaveLength(1);
  expect(screen.getByRole("heading", { level: 1, name: "Safety" })).toBeInTheDocument();
});

test("inspection detail lists findings and has the add form", async () => {
  renderAt("/projects/1/safety/inspections/5", { "GET /api/projects/1/inspections/5": ins, "GET /api/projects/1/findings": [fnd] });
  expect(await screen.findAllByTestId("finding-row")).toHaveLength(1);
  expect(screen.getByRole("button", { name: "Add finding" })).toBeInTheDocument();
});

test("finding detail renders", async () => {
  renderAt("/projects/1/safety/findings/9", { "GET /api/projects/1/findings/9": fnd });
  expect(await screen.findByText("Loose cable")).toBeInTheDocument();
});
