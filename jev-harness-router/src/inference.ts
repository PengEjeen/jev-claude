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
    throw new Error("INFERENCE_API_KEY is not set");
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
        throw new Error(`Unsupported question: ${id}`);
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

  const body = await response.json() as {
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

  if (!response.ok) {
    throw Object.assign(
      new Error(`Inference.sh HTTP ${response.status}: ${body.detail ?? body.title ?? "Request failed"}`),
      { status: response.status },
    );
  }

  const task = body.data;

  if (task?.status !== 10 || !task.output) {
    throw new Error(
      `Inference.sh task not completed: ${
        task?.status_text ?? "unknown"
      }`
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

    if (!answer) {
      throw new Error(`Missing Inference.sh answer: ${id}`);
    }

    answers[id] = {
      ...answer,
      type: q.type,
    };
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
