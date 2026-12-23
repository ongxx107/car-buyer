import { describe, expect, it } from "vitest";
import type { Message, SessionSnapshot, TurnEvent } from "../api/types";
import {
  conversationReducer,
  initialConversation,
  latestListingsId,
  nodeActivity,
  type Action,
  type Conversation,
} from "./conversation";

const text = (id: string, role: "user" | "assistant", body: string): Message => ({
  id,
  role,
  kind: "text",
  text: body,
  payload: null,
  degraded: false,
});

const snapshot = (overrides: Partial<SessionSnapshot> = {}): SessionSnapshot => ({
  id: "s1",
  status: "awaiting_user",
  messages: [text("m0", "assistant", "Hi!")],
  needs: [],
  filters: [],
  relaxations: [],
  total_matches: null,
  ...overrides,
});

const run = (actions: Action[], from: Conversation = initialConversation) =>
  actions.reduce(conversationReducer, from);

const event = (turnEvent: TurnEvent): Action => ({ type: "event", event: turnEvent });

const ready = run([{ type: "loaded", snapshot: snapshot() }]);

describe("conversationReducer", () => {
  it("shows the buyer's message at once and swaps it for the server's copy", () => {
    const sent = run([{ type: "sent", id: "local-1", text: "an SUV" }], ready);
    expect(sent.status).toBe("running");
    expect(sent.messages.at(-1)).toMatchObject({ id: "local-1", role: "user", text: "an SUV" });

    const echoed = run([event({ name: "message", data: text("m1", "user", "an SUV") })], sent);
    expect(echoed.messages.map((m) => m.id)).toEqual(["m0", "m1"]);
    expect(echoed.pendingId).toBeNull();
  });

  it("takes the message back out when the server refuses it", () => {
    const state = run(
      [
        { type: "sent", id: "local-1", text: "hello" },
        { type: "rejected", message: "This conversation has ended" },
      ],
      ready,
    );
    expect(state.messages.map((m) => m.id)).toEqual(["m0"]);
    expect(state.status).toBe("awaiting_user");
    expect(state.error).toBe("This conversation has ended");
  });

  it("tracks each visit to a workflow node", () => {
    const state = run(
      [
        { type: "sent", id: "local-1", text: "x" },
        event({ name: "step_done", data: { node: "wait_for_user" } }),
        event({ name: "step", data: { node: "search_inventory", label: "", detail: "SUV" } }),
        event({ name: "step_done", data: { node: "search_inventory" } }),
        event({ name: "step", data: { node: "relax_filters", label: "", detail: "any city" } }),
        event({ name: "step_done", data: { node: "relax_filters" } }),
        event({ name: "step", data: { node: "search_inventory", label: "", detail: "SUV again" } }),
      ],
      ready,
    );

    expect(nodeActivity(state.steps, "wait_for_user")).toEqual({
      status: "done",
      detail: null,
      visits: 1,
    });
    expect(nodeActivity(state.steps, "search_inventory")).toEqual({
      status: "active",
      detail: "SUV again",
      visits: 2,
    });
    expect(nodeActivity(state.steps, "rank_listings").status).toBe("idle");
  });

  it("treats repeated progress from a running node as one visit", () => {
    const state = run(
      [
        event({ name: "step", data: { node: "research_listing", label: "", detail: "Golf" } }),
        event({ name: "step", data: { node: "research_listing", label: "", detail: "Web search" } }),
      ],
      ready,
    );
    expect(state.steps).toEqual([
      { node: "research_listing", detail: "Web search", status: "active" },
    ]);
  });

  it("merges partial state updates into the side panel view", () => {
    const state = run(
      [
        event({ name: "state", data: { needs: ["SUV"] } }),
        event({ name: "state", data: { total_matches: 12 } }),
      ],
      ready,
    );
    expect(state.view).toMatchObject({ needs: ["SUV"], total_matches: 12, filters: [] });
  });

  it("lets the closing snapshot replace what the stream built up", () => {
    const final = snapshot({
      status: "ended",
      messages: [text("m0", "assistant", "Hi!"), text("m1", "user", "bye")],
      needs: ["SUV"],
    });
    const state = run(
      [
        { type: "sent", id: "local-1", text: "bye" },
        event({ name: "step", data: { node: "understand", label: "", detail: null } }),
        event({ name: "done", data: final }),
      ],
      ready,
    );

    expect(state.status).toBe("ended");
    expect(state.messages).toEqual(final.messages);
    expect(state.view.needs).toEqual(["SUV"]);
    expect(state.steps.every((step) => step.status === "done")).toBe(true);
  });

  it("stops the spinner and keeps the conversation usable after a failed turn", () => {
    const state = run(
      [
        { type: "sent", id: "local-1", text: "x" },
        event({ name: "step", data: { node: "understand", label: "", detail: null } }),
        event({ name: "error", data: { message: "Something went wrong" } }),
      ],
      ready,
    );
    expect(state.status).toBe("awaiting_user");
    expect(state.error).toBe("Something went wrong");
    expect(state.steps[0]?.status).toBe("done");
  });

  it("keeps waiting when only the connection was lost", () => {
    const state = run(
      [
        { type: "sent", id: "local-1", text: "x" },
        { type: "interrupted", message: "Connection lost" },
      ],
      ready,
    );
    expect(state.status).toBe("running");
    expect(state.notice).toBe("Connection lost");
  });

  it("keeps the visited steps when the same conversation is refreshed, not when another opens", () => {
    const visited = run(
      [event({ name: "step_done", data: { node: "understand" } })],
      ready,
    );
    const same = run([{ type: "loaded", snapshot: snapshot() }], visited);
    const other = run([{ type: "loaded", snapshot: snapshot({ id: "s2" }) }], visited);

    expect(same.steps).toHaveLength(1);
    expect(other.steps).toEqual([]);
    expect(other.sessionId).toBe("s2");
  });

  it("explains the wait until a refresh shows the turn has finished", () => {
    const waiting = run(
      [
        { type: "sent", id: "local-1", text: "x" },
        event({ name: "step", data: { node: "understand", label: "", detail: null } }),
        { type: "interrupted", message: "Connection lost" },
        { type: "loaded", snapshot: snapshot({ status: "running" }) },
      ],
      ready,
    );
    expect(waiting.notice).toBe("Connection lost");
    expect(waiting.steps[0]?.status).toBe("active");

    const caughtUp = run([{ type: "loaded", snapshot: snapshot() }], waiting);
    expect(caughtUp.notice).toBeNull();
    expect(caughtUp.status).toBe("awaiting_user");
    expect(caughtUp.steps[0]?.status).toBe("done");
  });

  it("clears the previous error and notice when the next message is sent", () => {
    const failed = run([event({ name: "error", data: { message: "boom" } })], ready);
    expect(run([{ type: "sent", id: "local-2", text: "again" }], failed).error).toBeNull();
  });
});

describe("latestListingsId", () => {
  it("points at the most recent list, the one the agent's numbers refer to", () => {
    const list = (id: string): Message => ({
      id,
      role: "assistant",
      kind: "listings",
      text: "",
      degraded: false,
      payload: { summary: "", items: [], total: 0, relaxations: [], notes: [] },
    });
    expect(latestListingsId([list("a"), text("b", "user", "more"), list("c")])).toBe("c");
    expect(latestListingsId([text("b", "user", "hi")])).toBeNull();
  });
});
