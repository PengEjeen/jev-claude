import { useState } from "react";
import { api } from "../../../api";
import { useProject } from "../../../project/useProject";
import { Link } from "../../../shell/router";
import { Alert, Async, Button, Card, Field, Table, useFetch } from "../../../ui";
import type { Meeting } from "../types";

export default function MeetingList() {
  const { pid } = useProject();
  const state = useFetch<Meeting[]>(`/api/projects/${pid}/meetings`);
  const [title, setTitle] = useState("");
  const [day, setDay] = useState("");
  const [body, setBody] = useState("");
  const [error, setError] = useState("");

  async function create(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api(`/api/projects/${pid}/meetings`, { method: "POST", body: { title, held_on: day, body } });
      setTitle(""); setDay(""); setBody(""); setError("");
      state.reload();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div>
      <h1>Meetings</h1>
      <Async state={state} isEmpty={(m) => m.length === 0} emptyText="No meetings yet.">
        {(rows) => (
          <Table rows={rows} rowKey={(m) => m.id} rowTestId="meeting-row" columns={[
            { header: "Date", cell: (m) => m.held_on },
            { header: "Title", cell: (m) => <Link to={`/projects/${pid}/meetings/${m.id}`}>{m.title}</Link> },
            { header: "Author", cell: (m) => m.author.name },
          ]} />
        )}
      </Async>
      <form onSubmit={create}>
        <Card>
          <h2>New meeting</h2>
          <Field label="Title" id="mtg-title"><input id="mtg-title" value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
          <Field label="Meeting date" id="mtg-date"><input id="mtg-date" type="date" value={day} onChange={(e) => setDay(e.target.value)} /></Field>
          <Field label="Minutes" id="mtg-body"><textarea id="mtg-body" value={body} onChange={(e) => setBody(e.target.value)} /></Field>
          {error && <Alert>{error}</Alert>}
          <Button type="submit">Create meeting</Button>
        </Card>
      </form>
    </div>
  );
}
