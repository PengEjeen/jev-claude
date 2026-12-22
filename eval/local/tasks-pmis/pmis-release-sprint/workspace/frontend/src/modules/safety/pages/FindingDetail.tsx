import { useProject } from "../../../project/useProject";
import { Link, useParams } from "../../../shell/router";
import { Async, Card, useFetch } from "../../../ui";
import type { Finding } from "../types";

export default function FindingDetail() {
  const { pid } = useProject();
  const { fid } = useParams();
  const state = useFetch<Finding>(`/api/projects/${pid}/findings/${fid}`);
  return (
    <div>
      <Async state={state}>
        {(f) => (
          <>
            <p><Link to={`/projects/${pid}/safety/inspections/${f.inspection_id}`}>Back to inspection</Link></p>
            <Card>
              <h1>{f.number}</h1>
              <p><span className={`badge ${f.severity}`}>{f.severity}</span></p>
              <p>{f.description}</p>
            </Card>
          </>
        )}
      </Async>
    </div>
  );
}
