import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import App from "../App";
import { alice, renderAt, stubFetch } from "../testUtils";

test("login form submits credentials", async () => {
  const calls = stubFetch({ "GET /api/auth/me": alice, "POST /api/auth/login": alice, "GET /api/projects": [] });
  window.history.pushState({}, "", "/login");
  render(<App />);
  fireEvent.change(screen.getByLabelText("Username"), { target: { value: "alice" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "pass1234" } });
  fireEvent.click(screen.getByRole("button", { name: "Log in" }));
  await waitFor(() => expect(calls).toContain("POST /api/auth/login"));
});

test("project list renders", async () => {
  renderAt("/");
  expect(await screen.findByText("Apollo")).toBeInTheDocument();
});

test("project hub links to the four modules and the nav shows them", async () => {
  renderAt("/projects/1");
  expect(await screen.findByRole("heading", { name: "Apollo" })).toBeInTheDocument();
  for (const label of ["Documents", "Schedule", "Safety", "Meetings"]) {
    expect(screen.getAllByRole("link", { name: new RegExp(label) }).length).toBeGreaterThanOrEqual(2); // nav + hub card
  }
});

test("unknown project shows an error", async () => {
  renderAt("/projects/99/documents");
  expect(await screen.findByText("Project not found")).toBeInTheDocument();
});

test("unknown route shows Not found", async () => {
  renderAt("/nope");
  expect(await screen.findByText("Not found")).toBeInTheDocument();
});
