import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useReducer, useRef } from "react";
import { api, ApiError } from "../api/client";
import type { SessionSnapshot } from "../api/types";
import { conversationReducer, initialConversation } from "./conversation";

const STORAGE_KEY = "car-buyer.session";
const POLL_MS = 1500;
/** A stream that has been silent this long is checked against the server's state. */
const QUIET_MS = 6000;

/** The event stream of the turn in progress. */
interface Attached {
  controller: AbortController;
  /** The server took the message; before that, a failure means it was refused. */
  accepted: boolean;
  lastActivity: number;
}

function describe(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  return "The assistant cannot be reached. Is the API running?";
}

function remember(sessionId: string) {
  try {
    localStorage.setItem(STORAGE_KEY, sessionId);
  } catch {
    // Storage can be unavailable (private mode); the chat still works for this visit.
  }
}

function recall(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

let localIds = 0;

/**
 * Owns one conversation: restores or creates the session, sends messages, folds the
 * event stream into state, and catches up by polling when a turn is running without a
 * stream attached (after a reload, or when the connection dropped).
 */
export function useConversation() {
  const [state, dispatch] = useReducer(conversationReducer, initialConversation);
  const queryClient = useQueryClient();

  /** The session on screen. Replies for a session the user has left are ignored. */
  const current = useRef<string | null>(null);
  /** Set while a turn's event stream is attached. */
  const stream = useRef<Attached | null>(null);
  /** Counts session switches, so a slow load cannot overwrite a newer one. */
  const generation = useRef(0);

  const detach = useCallback(() => {
    stream.current?.controller.abort(); // stops listening; the turn keeps running on the server
    stream.current = null;
  }, []);

  const start = useCallback(
    async (sessionId: string | null) => {
      const mine = ++generation.current;
      detach();
      current.current = null;
      try {
        let snapshot: SessionSnapshot | null = null;
        if (sessionId) {
          try {
            snapshot = await api.session(sessionId);
          } catch (error) {
            // A session that no longer exists (database reset) is replaced by a new one.
            if (!(error instanceof ApiError && error.status === 404)) throw error;
          }
        }
        snapshot ??= await api.createSession();
        if (generation.current !== mine) return;
        current.current = snapshot.id;
        remember(snapshot.id);
        dispatch({ type: "loaded", snapshot });
      } catch (error) {
        if (generation.current === mine) {
          dispatch({ type: "unavailable", message: describe(error) });
        }
      }
    },
    [detach],
  );

  const switchTo = useCallback(
    (sessionId: string | null) => {
      dispatch({ type: "loading" });
      void start(sessionId);
    },
    [start],
  );

  const booted = useRef(false);
  useEffect(() => {
    if (booted.current) return; // StrictMode runs effects twice; one session is enough
    booted.current = true;
    void start(recall());
  }, [start]);

  useEffect(() => detach, [detach]);

  const refresh = useCallback(async (sessionId: string) => {
    try {
      const snapshot = await api.session(sessionId);
      // A stream attached in the meantime is fresher than this snapshot.
      if (current.current === sessionId && !stream.current) {
        dispatch({ type: "loaded", snapshot });
      }
    } catch {
      // Transient: polling tries again.
    }
  }, []);

  /** Returns false when the message was not accepted, so the caller can restore the draft. */
  const send = useCallback(
    async (text: string): Promise<boolean> => {
      const sessionId = current.current;
      if (!sessionId || stream.current) return false;

      const controller = new AbortController();
      const attached: Attached = { controller, accepted: false, lastActivity: Date.now() };
      stream.current = attached;
      dispatch({ type: "sent", id: `local-${++localIds}`, text });

      const turn = { outcome: "open" as "open" | "done" | "error" };
      try {
        await api.sendMessage(
          sessionId,
          text,
          {
            onOpen: () => {
              attached.accepted = true;
              attached.lastActivity = Date.now();
            },
            onEvent: (event) => {
              attached.lastActivity = Date.now();
              if (current.current !== sessionId) return;
              if (event.name === "done" || event.name === "error") turn.outcome = event.name;
              dispatch({ type: "event", event });
            },
          },
          controller.signal,
        );
      } catch (error) {
        // Aborted: the user moved on, or the watchdog below already applied the result.
        if (controller.signal.aborted) return true;
        if (!attached.accepted) {
          dispatch({ type: "rejected", message: describe(error) });
          // A refusal means our picture of the session was stale (ended or busy elsewhere).
          if (error instanceof ApiError) void refresh(sessionId);
          return false;
        }
        // Accepted, then the connection broke: the turn is still running on the server.
      } finally {
        if (stream.current === attached) stream.current = null;
      }

      if (current.current !== sessionId) return true;
      if (turn.outcome === "open") {
        dispatch({ type: "interrupted", message: "Connection lost — catching up…" });
      }
      if (turn.outcome !== "done") void refresh(sessionId);
      void queryClient.invalidateQueries({ queryKey: ["sessions"] });
      return true;
    },
    [queryClient, refresh],
  );

  /**
   * A proxy can drop the upstream connection without closing ours, which leaves a
   * stream that never ends. If the server says the turn is over while our stream is
   * still open, the snapshot is the result and the stream is abandoned.
   */
  const checkStalled = useCallback(
    async (sessionId: string, attached: Attached) => {
      try {
        const snapshot = await api.session(sessionId);
        if (current.current !== sessionId || stream.current !== attached) return;
        if (snapshot.status === "running") return;
        attached.controller.abort();
        stream.current = null;
        dispatch({ type: "loaded", snapshot });
        void queryClient.invalidateQueries({ queryKey: ["sessions"] });
      } catch {
        // Transient: the next quiet period checks again.
      }
    },
    [queryClient],
  );

  // While a turn is running: without a stream (after a reload or a lost connection)
  // poll for the result; with one, only look when it has gone quiet.
  const waiting = state.phase === "ready" && state.status === "running";
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => {
      const sessionId = current.current;
      if (!sessionId) return;
      const attached = stream.current;
      if (!attached) {
        void refresh(sessionId);
      } else if (attached.accepted && Date.now() - attached.lastActivity >= QUIET_MS) {
        attached.lastActivity = Date.now();
        void checkStalled(sessionId, attached);
      }
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [waiting, refresh, checkStalled]);

  return {
    state,
    send,
    newChat: useCallback(() => switchTo(null), [switchTo]),
    open: useCallback((sessionId: string) => switchTo(sessionId), [switchTo]),
    retry: useCallback(() => switchTo(recall()), [switchTo]),
  };
}
