import { PanelRight, Plus } from "lucide-react";
import type { Meta } from "../api/types";
import { HistoryMenu } from "./HistoryMenu";

function BrainBadge({ brain }: { brain: Meta["brain"] }) {
  const online = brain.mode === "claude";
  return (
    <span
      title={brain.note ?? undefined}
      className="hidden h-7 items-center gap-1.5 rounded-full border border-line bg-surface px-2.5 text-xs font-medium text-ink md:inline-flex"
    >
      <span className={`size-1.5 rounded-full ${online ? "bg-good" : "bg-warn"}`} aria-hidden />
      {online ? `Claude · ${brain.model}` : "Offline rules"}
    </span>
  );
}

interface Props {
  meta: Meta | undefined;
  sessionId: string | null;
  onNewChat: () => void;
  onOpenSession: (sessionId: string) => void;
  onShowPanel: () => void;
}

export function Header({ meta, sessionId, onNewChat, onOpenSession, onShowPanel }: Props) {
  return (
    <header className="relative border-b border-line bg-surface">
      <div className="mx-auto flex h-14 max-w-7xl items-center gap-3 px-4 sm:px-6">
        <img src="/favicon.svg" alt="" className="size-7" />
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-[15px] font-semibold leading-tight">Car Buyer Agent</h1>
          <p className="hidden truncate text-xs leading-tight text-muted sm:block">
            A LangGraph workflow over a used-car inventory
          </p>
        </div>

        {meta && <BrainBadge brain={meta.brain} />}
        <HistoryMenu currentId={sessionId} onOpen={onOpenSession} />
        <button
          type="button"
          onClick={onNewChat}
          aria-label="New chat"
          className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-accent px-2.5 text-sm font-medium text-on-accent transition-colors hover:bg-accent-strong sm:px-3"
        >
          <Plus className="size-4" aria-hidden />
          <span className="hidden sm:inline">New chat</span>
        </button>
        <button
          type="button"
          onClick={onShowPanel}
          aria-label="Show what the agent is doing"
          className="grid size-9 place-items-center rounded-lg text-ink transition-colors hover:bg-sunken lg:hidden"
        >
          <PanelRight className="size-5" aria-hidden />
        </button>
      </div>
    </header>
  );
}
