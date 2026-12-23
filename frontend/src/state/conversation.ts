import type { AgentView, Message, SessionSnapshot, TurnEvent } from "../api/types";

/** One visit to a workflow node during the current turn. */
export interface StepRun {
  node: string;
  detail: string | null;
  status: "active" | "done";
}

export interface Conversation {
  /** `loading` until the first snapshot arrives; `unavailable` when the API cannot be reached. */
  phase: "loading" | "ready" | "unavailable";
  sessionId: string | null;
  status: SessionSnapshot["status"];
  messages: Message[];
  view: AgentView;
  /** Node visits of the turn in progress (or of the last one), in order. */
  steps: StepRun[];
  /** Id of the buyer's message shown before the server has confirmed it. */
  pendingId: string | null;
  notice: string | null;
  error: string | null;
}

export type Action =
  | { type: "loading" }
  | { type: "loaded"; snapshot: SessionSnapshot }
  | { type: "unavailable"; message: string }
  | { type: "sent"; id: string; text: string }
  | { type: "rejected"; message: string }
  | { type: "event"; event: TurnEvent }
  | { type: "interrupted"; message: string };

const EMPTY_VIEW: AgentView = { needs: [], filters: [], relaxations: [], total_matches: null };

export const initialConversation: Conversation = {
  phase: "loading",
  sessionId: null,
  status: "awaiting_user",
  messages: [],
  view: EMPTY_VIEW,
  steps: [],
  pendingId: null,
  notice: null,
  error: null,
};

function viewOf(snapshot: SessionSnapshot): AgentView {
  const { needs, filters, relaxations, total_matches } = snapshot;
  return { needs, filters, relaxations, total_matches };
}

const finished = (steps: StepRun[]): StepRun[] =>
  steps.map((step) => (step.status === "active" ? { ...step, status: "done" } : step));

function applyEvent(state: Conversation, event: TurnEvent): Conversation {
  switch (event.name) {
    case "step": {
      const { node, detail } = event.data;
      const last = state.steps.at(-1);
      // A node may report progress more than once while it runs: same visit, new detail.
      if (last?.status === "active" && last.node === node) {
        return { ...state, steps: [...state.steps.slice(0, -1), { ...last, detail }] };
      }
      return { ...state, steps: [...finished(state.steps), { node, detail, status: "active" }] };
    }

    case "step_done": {
      const { node } = event.data;
      const open = state.steps.findLastIndex((s) => s.node === node && s.status === "active");
      if (open === -1) {
        // Nodes that finish without reporting progress still count as visited.
        return { ...state, steps: [...state.steps, { node, detail: null, status: "done" }] };
      }
      return {
        ...state,
        steps: state.steps.map((step, i) => (i === open ? { ...step, status: "done" } : step)),
      };
    }

    case "message": {
      const message = event.data;
      // The server echoes the buyer's message with its real id: swap it for our placeholder.
      if (message.role === "user" && state.pendingId) {
        return {
          ...state,
          pendingId: null,
          messages: state.messages.map((m) => (m.id === state.pendingId ? message : m)),
        };
      }
      const known = state.messages.some((m) => m.id === message.id);
      return {
        ...state,
        messages: known
          ? state.messages.map((m) => (m.id === message.id ? message : m))
          : [...state.messages, message],
      };
    }

    case "state":
      return { ...state, view: { ...state.view, ...event.data } };

    case "notice":
      return { ...state, notice: event.data.text };

    case "done":
      // The closing snapshot is authoritative: it replaces whatever the stream built up.
      return {
        ...state,
        status: event.data.status,
        messages: event.data.messages,
        view: viewOf(event.data),
        steps: finished(state.steps),
        pendingId: null,
      };

    case "error":
      return {
        ...state,
        status: "awaiting_user",
        steps: finished(state.steps),
        pendingId: null,
        error: event.data.message,
      };
  }
}

export function conversationReducer(state: Conversation, action: Action): Conversation {
  switch (action.type) {
    case "loading":
      return { ...initialConversation };

    case "loaded": {
      const { snapshot } = action;
      // A refresh of the conversation already on screen keeps what the snapshot does
      // not carry: the visited steps, a failure message, and — while the turn is
      // still running — the notice that explains the wait.
      const same = snapshot.id === state.sessionId;
      return {
        ...initialConversation,
        phase: "ready",
        sessionId: snapshot.id,
        status: snapshot.status,
        messages: snapshot.messages,
        view: viewOf(snapshot),
        steps: same ? (snapshot.status === "running" ? state.steps : finished(state.steps)) : [],
        error: same ? state.error : null,
        notice: same && snapshot.status === "running" ? state.notice : null,
      };
    }

    case "unavailable":
      return { ...initialConversation, phase: "unavailable", error: action.message };

    case "sent":
      return {
        ...state,
        status: "running",
        steps: [],
        notice: null,
        error: null,
        pendingId: action.id,
        messages: [
          ...state.messages,
          { id: action.id, role: "user", kind: "text", text: action.text, payload: null, degraded: false },
        ],
      };

    case "rejected":
      // The server never accepted the message: take the placeholder back out.
      return {
        ...state,
        status: "awaiting_user",
        pendingId: null,
        messages: state.messages.filter((m) => m.id !== state.pendingId),
        error: action.message,
      };

    case "interrupted":
      // The stream broke mid-turn. The turn keeps running on the server, so stay in
      // `running` and let polling pick up the result.
      return { ...state, notice: action.message };

    case "event":
      return applyEvent(state, action.event);
  }
}

/** Per-node summary for the workflow panel. */
export interface NodeActivity {
  status: "idle" | "active" | "done";
  detail: string | null;
  visits: number;
}

export function nodeActivity(steps: StepRun[], node: string): NodeActivity {
  const visits = steps.filter((step) => step.node === node);
  const last = visits.at(-1);
  if (!last) return { status: "idle", detail: null, visits: 0 };
  return { status: last.status, detail: last.detail, visits: visits.length };
}

/** Number of the last listings message; only its cards refer to what the agent has on screen. */
export function latestListingsId(messages: Message[]): string | null {
  return messages.findLast((m) => m.kind === "listings")?.id ?? null;
}
