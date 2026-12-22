import { useProject } from "../../../project/useProject";
import { Link, useParams } from "../../../shell/router";
import { Async, Card, useFetch } from "../../../ui";
import type { DocumentDetail as Doc } from "../types";

export default function DocumentDetail() {
  const { pid } = useProject();
  const { did } = useParams();
  const state = useFetch<Doc>(`/api/projects/${pid}/documents/${did}`);
  return (
    <div>
      <p><Link to={`/projects/${pid}/documents`}>Back to documents</Link></p>
      <Async state={state}>
        {(doc) => (
          <Card>
            <h1>{doc.title}</h1>
            <p className="muted">{doc.number} · by {doc.author.name}</p>
            <p>{doc.body}</p>
            <p><a className="btn" href={`/api/projects/${pid}/documents/${doc.id}/download`}>Download {doc.original_name}</a></p>
          </Card>
        )}
      </Async>
    </div>
  );
}
