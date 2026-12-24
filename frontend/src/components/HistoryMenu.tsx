import { useQuery } from "@tanstack/react-query";
import { History } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { timeAgo } from "../lib/format";

interface Props {
  currentId: string | null;
  onOpen: (sessionId: string) => void;
}

export function HistoryMenu({ currentId, onOpen }: Props) {
  const [open, setOpen] = useState(false);
  const container = useRef<HTMLDivElement>(null);
  const sessions = useQuery({ queryKey: ["sessions"], queryFn: api.sessions, enabled: open });

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (!container.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  // A conversation only gets a title with its first message; untitled ones are empty.
  const started = sessions.data?.filter((session) => session.title) ?? [];

  return (
    // On a phone the button is not at the edge of the screen and the menu is almost as
    // wide as the screen, so there the menu hangs from the header, not from the button.
    <div ref={container} className="sm:relative">
      <button
        type="button"
        aria-expanded={open}
        aria-haspopup="true"
        onClick={() => setOpen((value) => !value)}
        className="inline-flex h-9 items-center gap-1.5 rounded-lg px-2.5 text-sm font-medium text-ink transition-colors hover:bg-sunken"
      >
        <History className="size-4" aria-hidden />
        <span className="hidden sm:inline">History</span>
        <span className="sr-only sm:hidden">History</span>
      </button>

      {open && (
        <div className="absolute right-4 z-30 mt-2 w-80 max-w-[calc(100vw-2rem)] overflow-hidden rounded-xl border border-line bg-surface shadow-lg sm:right-0">
          <p className="border-b border-line px-4 py-2.5 text-xs font-semibold uppercase tracking-wide text-muted">
            Recent conversations
          </p>
          {sessions.isPending ? (
            <p className="px-4 py-3 text-sm text-muted">Loading…</p>
          ) : sessions.isError ? (
            <p className="px-4 py-3 text-sm text-bad">Could not load the history.</p>
          ) : started.length === 0 ? (
            <p className="px-4 py-3 text-sm text-muted">No earlier conversations yet.</p>
          ) : (
            <ul className="max-h-80 overflow-y-auto py-1">
              {started.map((session) => (
                <li key={session.id}>
                  <button
                    type="button"
                    aria-current={session.id === currentId ? "true" : undefined}
                    onClick={() => {
                      setOpen(false);
                      if (session.id !== currentId) onOpen(session.id);
                    }}
                    className="block w-full px-4 py-2 text-left transition-colors hover:bg-sunken aria-[current]:bg-accent-soft"
                  >
                    <span className="block truncate text-sm text-ink">{session.title}</span>
                    <span className="block text-xs text-muted">
                      {timeAgo(session.updated_at)}
                      {session.status === "ended" && " · ended"}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
