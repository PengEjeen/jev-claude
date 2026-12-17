import type {
  Questions,
  SystemOneResult,
} from "@typesafe-ai/sdk";

const APP = "autotrust/jev-27b-vl";

function text(value: unknown): string {
  if (value == null) return "";
  return typeof value === "string"
    ? value
    : JSON.stringify(value);
}

/** Marks an error so the caller does not report it as a network problem. */
function fault(failure: "config" | "protocol", message: string): Error {
  return Object.assign(new Error(message), { failure });
}

export async function inferenceSystemOne<Q extends Questions>(
  state: unknown,
  questions: Q,
  signal?: AbortSignal,
): Promise<{
  data: SystemOneResult<Q>;
  requestId: string | undefined;
}> {
  const key = process.env.INFERENCE_API_KEY;

  if (!key) {
    throw fault("config", "INFERENCE_API_KEY is not set");
  }

  const choices = [];
  const scores = [];
  const nouls = [];

  for (const [id, q] of Object.entries(questions)) {
    const instructions = text(q.instructions);

    switch (q.type) {
      case "choice": {
        const entries = Object.entries(q.criteria);

        choices.push({
          id,
          instructions: [
            instructions,
            ...entries.map(([name, desc]) =>
              `${name}: ${text(desc)}`
            ),
          ].join("\n"),
          options: entries.map(([name]) => ({ name })),
        });
        break;
      }

      case "score":
        scores.push({
          id,
          instructions,
          levels: q.criteria.map(text),
        });
        break;

      case "noul":
        nouls.push({
          id,
          instructions: [
            instructions,
            text(q.criteria),
          ].filter(Boolean).join("\n"),
        });
        break;

      default:
        throw fault("config", `Unsupported question: ${id}`);
    }
  }

  const timeout = AbortSignal.timeout(8000);

  const response = await fetch(
    "https://api.inference.sh/apps/run",
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${key}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        app: APP,
        input: {
          state,
          choices,
          scores,
          nouls,
        },
        wait: true,
      }),
      signal: signal
        ? AbortSignal.any([signal, timeout])
        : timeout,
    }
  );

  type Body = {
    detail?: string;
    title?: string;
    data?: {
      id?: string;
      status: number;
      status_text?: string;
      output?: {
        choices?: Record<string, Record<string, unknown>>;
        scores?: Record<string, Record<string, unknown>>;
        nouls?: Record<string, Record<string, unknown>>;
        model?: string;
        input_tokens?: number;
      };
    };
  };

  const raw = await response.text();
  let body: Body | null = null;
  try {
    body = JSON.parse(raw) as Body | null;
  } catch {
    // An error page is often HTML; the status below still says what happened.
  }

  if (!response.ok) {
    throw Object.assign(
      new Error(`Inference.sh HTTP ${response.status}: ${body?.detail ?? body?.title ?? "Request failed"}`),
      { status: response.status },
    );
  }

  if (!body) {
    throw fault("protocol", "Inference.sh response is not a JSON object");
  }

  const task = body.data;

  if (task?.status !== 10 || !task.output) {
    throw fault(
      "protocol",
      `Inference.sh task not completed: ${
        task?.status_text ?? "unknown"
      }`,
    );
  }

  const output = task.output;
  const answers: Record<string, unknown> = {};

  for (const [id, q] of Object.entries(questions)) {
    const group =
      q.type === "choice" ? output.choices :
      q.type === "score" ? output.scores :
      output.nouls;

    const answer = group?.[id];

    // Left out, as TypeSafe would: the policy decides which answers it cannot do without,
    // and one missing answer must not discard the others.
    if (!answer) continue;

    answers[id] = {
      ...answer,
      type: q.type,
    };
  }

  if (Object.keys(answers).length === 0 && Object.keys(questions).length > 0) {
    throw fault("protocol", "Inference.sh response has no answers");
  }

  return {
    data: {
      answers,
      model: output.model ?? APP,
      usage: {
        input_tokens: output.input_tokens ?? 0,
        output_tokens: 0,
      },
    } as SystemOneResult<Q>,
    requestId: task.id,
  };
}
