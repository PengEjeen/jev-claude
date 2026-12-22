import { screen } from "@testing-library/react";
import { alice, renderAt } from "../../../testUtils";

const mtg = { id: 2, project_id: 1, title: "Kickoff", held_on: "2026-03-02", body: "Agreed scope", author: alice, created_at: "" };

test("meeting list renders", async () => {
  renderAt("/projects/1/meetings", { "GET /api/projects/1/meetings": [mtg, { ...mtg, id: 3 }] });
  expect(await screen.findAllByTestId("meeting-row")).toHaveLength(2);
  expect(screen.getByRole("heading", { level: 1, name: "Meetings" })).toBeInTheDocument();
});

test("meeting detail renders minutes", async () => {
  renderAt("/projects/1/meetings/2", { "GET /api/projects/1/meetings/2": mtg });
  expect(await screen.findByText("Agreed scope")).toBeInTheDocument();
});
