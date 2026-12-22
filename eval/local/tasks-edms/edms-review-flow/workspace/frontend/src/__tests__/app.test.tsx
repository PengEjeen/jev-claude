import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import App from "../App";

const alice = { id: 1, username: "alice", name: "Alice" };
const doc = { id: 7, number: "DOC-0001", title: "Launch plan", author: alice, created_at: "", updated_at: "" };

function stubFetch(routes: Record<string, unknown>) {
  const calls: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const path = url.split("?")[0]; // query strings are ignored so the stubs survive added parameters
    const key = `${method} ${path}`;
    calls.push(key);
    if (!(key in routes)) {
      // routes this test does not care about answer an empty list; unknown auth calls stay 401
      if (method === "GET" && path !== "/api/auth/me") return new Response("[]", { status: 200 });
      return new Response(JSON.stringify({ detail: "Not authenticated" }), { status: 401 });
    }
    return new Response(JSON.stringify(routes[key]), { status: 200 });
  }));
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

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
  stubFetch({ "GET /api/auth/me": alice, "GET /api/projects": [{ id: 1, name: "Apollo", role: "member" }] });
  window.history.pushState({}, "", "/");
  render(<App />);
  expect(await screen.findByText("Apollo")).toBeInTheDocument();
});

test("document list renders rows", async () => {
  stubFetch({ "GET /api/auth/me": alice, "GET /api/projects/1/documents": [doc, { ...doc, id: 8, number: "DOC-0002" }] });
  window.history.pushState({}, "", "/projects/1");
  render(<App />);
  expect(await screen.findAllByTestId("document-row")).toHaveLength(2);
  expect(screen.getByRole("button", { name: "Create document" })).toBeInTheDocument();
});

test("document detail renders body", async () => {
  stubFetch({ "GET /api/auth/me": alice, "GET /api/projects/1/documents/7": { ...doc, project_id: 1, body: "Hello body" } });
  window.history.pushState({}, "", "/projects/1/documents/7");
  render(<App />);
  expect(await screen.findByText("Hello body")).toBeInTheDocument();
  expect(screen.getByText("Launch plan")).toBeInTheDocument();
});

test("unknown route shows Not found", async () => {
  stubFetch({ "GET /api/auth/me": alice });
  window.history.pushState({}, "", "/nope");
  render(<App />);
  expect(await screen.findByText("Not found")).toBeInTheDocument();
});
