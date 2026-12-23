import { createSseParser } from "./sse";
import type { Meta, SessionSnapshot, SessionSummary, TurnEvent } from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function failure(response: Response): Promise<ApiError> {
  let message = `Request failed (${response.status})`;
  try {
    const body: unknown = await response.json();
    if (body && typeof body === "object" && "detail" in body && typeof body.detail === "string") {
      message = body.detail;
    }
  } catch {
    // Not JSON (for example a proxy error page): keep the generic message.
  }
  return new ApiError(response.status, message);
}

async function getJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init);
  if (!response.ok) throw await failure(response);
  return (await response.json()) as T;
}

export const api = {
  meta: () => getJson<Meta>("/api/meta"),
  sessions: () => getJson<SessionSummary[]>("/api/sessions"),
  session: (id: string, signal?: AbortSignal) =>
    getJson<SessionSnapshot>(`/api/sessions/${id}`, { signal }),
  createSession: () => getJson<SessionSnapshot>("/api/sessions", { method: "POST" }),

  /**
   * Post a message and read the agent's progress as it happens.
   *
   * Rejects with ApiError when the server refuses the message. `onOpen` fires once the
   * server has accepted it; a failure after that means the stream broke, not the turn.
   */
  async sendMessage(
    sessionId: string,
    text: string,
    handlers: { onOpen?: () => void; onEvent: (event: TurnEvent) => void },
    signal?: AbortSignal,
  ): Promise<void> {
    const response = await fetch(`/api/sessions/${sessionId}/messages`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({ text }),
      signal,
    });
    if (!response.ok) throw await failure(response);
    if (!response.body) throw new ApiError(response.status, "The server sent an empty reply");
    handlers.onOpen?.();

    const parser = createSseParser(({ name, data }) => {
      handlers.onEvent({ name, data: JSON.parse(data) } as TurnEvent);
    });
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      parser.push(value);
    }
    parser.end();
  },
};
