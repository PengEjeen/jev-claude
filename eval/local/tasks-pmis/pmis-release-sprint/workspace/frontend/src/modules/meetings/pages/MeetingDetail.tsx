import { useProject } from "../../../project/useProject";
import { Link, useParams } from "../../../shell/router";
import { Async, Card, useFetch } from "../../../ui";
import type { Meeting } from "../types";

export default function MeetingDetail() {
  const { pid } = useProject();
  const { mid } = useParams();
  const state = useFetch<Meeting>(`/api/projects/${pid}/meetings/${mid}`);
  return (
    <div>
      <p><Link to={`/projects/${pid}/meetings`}>Back to meetings</Link></p>
      <Async state={state}>
        {(m) => (
          <Card>
            <h1>{m.title}</h1>
            <p className="muted">{m.held_on} · recorded by {m.author.name}</p>
            <p className="minutes">{m.body}</p>
          </Card>
        )}
      </Async>
    </div>
  );
}
