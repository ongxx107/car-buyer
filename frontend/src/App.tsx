import { useQuery } from "@tanstack/react-query";
import { CircleAlert, LoaderCircle, WifiOff, X } from "lucide-react";
import { useCallback, useEffect, useRef } from "react";
import { api } from "./api/client";
import { AgentPanel } from "./components/AgentPanel";
import { Composer } from "./components/Composer";
import { Header } from "./components/Header";
import { Transcript } from "./components/Transcript";
import { useConversation } from "./state/useConversation";

const STARTERS = [
  "Automatic SUV under €30,000",
  "Electric car with at least 400 km range",
  "Family estate, diesel, less than 80,000 km",
  "Small petrol hatchback under €12,000",
];

export function App() {
  const { state, send, newChat, open, retry } = useConversation();
  const meta = useQuery({ queryKey: ["meta"], queryFn: api.meta, staleTime: Infinity });
  const panel = useRef<HTMLDialogElement>(null);

  const running = state.status === "running";
  const ended = state.status === "ended";
  const fresh = !state.messages.some((message) => message.role === "user");

  // The sheet stands in for the side panel on small screens. When the screen becomes
  // wide enough for the side panel (a rotated tablet, a resized window), close it:
  // an open modal keeps the page behind it inert.
  useEffect(() => {
    const wide = window.matchMedia("(min-width: 64rem)"); // Tailwind's `lg`
    const close = () => {
      if (wide.matches) panel.current?.close();
    };
    wide.addEventListener("change", close);
    return () => wide.removeEventListener("change", close);
  }, []);

  const inspect = useCallback(
    (number: number) => void send(`Tell me more about number ${number}`),
    [send],
  );

  return (
    <div className="flex h-full flex-col">
      <Header
        meta={meta.data}
        sessionId={state.sessionId}
        onNewChat={newChat}
        onOpenSession={open}
        onShowPanel={() => panel.current?.showModal()}
      />

      <div className="mx-auto flex min-h-0 w-full max-w-7xl flex-1">
        <main className="flex min-w-0 flex-1 flex-col">
          {state.phase === "loading" ? (
            <div className="grid flex-1 place-items-center text-muted" role="status">
              <span className="inline-flex items-center gap-2 text-sm">
                <LoaderCircle className="size-4 animate-spin" aria-hidden />
                Starting a conversation…
              </span>
            </div>
          ) : state.phase === "unavailable" ? (
            <div className="grid flex-1 place-items-center px-6">
              <div className="max-w-sm text-center">
                <WifiOff className="mx-auto size-8 text-muted" aria-hidden />
                <p className="mt-3 font-medium">{state.error}</p>
                <p className="mt-1 text-sm text-muted">
                  Start the stack with <code>docker compose up</code> and try again.
                </p>
                <button
                  type="button"
                  onClick={retry}
                  className="mt-4 rounded-lg bg-accent px-4 py-2 text-sm font-medium text-on-accent hover:bg-accent-strong"
                >
                  Try again
                </button>
              </div>
            </div>
          ) : (
            <>
              <Transcript
                messages={state.messages}
                steps={state.steps}
                workflow={meta.data?.workflow ?? []}
                running={running}
                onInspect={ended ? undefined : inspect}
              />

              {(state.error || state.notice) && (
                <div className="mx-auto w-full max-w-3xl px-4 pb-3 sm:px-6" role="alert">
                  <p
                    className={`flex items-start gap-2 rounded-xl px-3.5 py-2.5 text-sm ${
                      state.error ? "bg-bad-soft text-bad" : "bg-warn-soft text-warn"
                    }`}
                  >
                    <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
                    {state.error ?? state.notice}
                  </p>
                </div>
              )}

              {ended ? (
                <div className="mx-auto w-full max-w-3xl px-4 pb-4 sm:px-6">
                  <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-line bg-surface px-4 py-3">
                    <p className="text-sm text-muted">This conversation has ended.</p>
                    <button
                      type="button"
                      onClick={newChat}
                      className="rounded-lg bg-accent px-3 py-1.5 text-sm font-medium text-on-accent hover:bg-accent-strong"
                    >
                      Start a new chat
                    </button>
                  </div>
                </div>
              ) : (
                <Composer
                  key={state.sessionId}
                  disabled={running}
                  placeholder={
                    running ? "The assistant is working…" : "Describe the car you are looking for…"
                  }
                  suggestions={fresh ? STARTERS : []}
                  onSend={send}
                />
              )}
            </>
          )}
        </main>

        <aside
          aria-label="Agent state"
          className="hidden w-80 shrink-0 overflow-y-auto border-l border-line bg-surface lg:block"
        >
          <AgentPanel meta={meta.data} view={state.view} steps={state.steps} />
        </aside>
      </div>

      {/* Small screens: the same panel as a modal sheet. <dialog> brings the focus
          trap, Escape and the backdrop. It is never hidden with CSS while open: a
          hidden modal would still block the page. */}
      <dialog
        ref={panel}
        aria-label="Agent state"
        onClick={(event) => {
          if (event.target === event.currentTarget) event.currentTarget.close();
        }}
        className="m-0 ml-auto h-full max-h-none w-[min(22rem,90vw)] max-w-none overflow-y-auto border-l border-line bg-surface text-ink backdrop:bg-black/40"
      >
        <div className="sticky top-0 flex justify-end bg-surface px-3 pt-3">
          <button
            type="button"
            onClick={() => panel.current?.close()}
            aria-label="Close"
            className="grid size-8 place-items-center rounded-lg hover:bg-sunken"
          >
            <X className="size-5" aria-hidden />
          </button>
        </div>
        <AgentPanel meta={meta.data} view={state.view} steps={state.steps} />
      </dialog>
    </div>
  );
}
