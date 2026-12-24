import { LoaderCircle } from "lucide-react";
import { useLayoutEffect, useRef } from "react";
import type { Message, WorkflowNode } from "../api/types";
import { latestListingsId, type StepRun } from "../state/conversation";
import { ListingsMessage } from "./ListingsMessage";
import { Markdown } from "./Markdown";
import { ReportMessage } from "./ReportMessage";

interface BubbleProps {
  message: Message;
  onInspect?: (number: number) => void;
  busy: boolean;
}

function Bubble({ message, onInspect, busy }: BubbleProps) {
  if (message.role === "user") {
    // No entrance animation: the placeholder is replaced by the server's copy under a
    // new id, and an animated bubble would visibly re-enter.
    return (
      <div className="flex justify-end">
        <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-accent px-4 py-2.5 text-on-accent">
          {message.text}
        </p>
      </div>
    );
  }

  return (
    <div className="max-w-full animate-rise sm:max-w-[92%]">
      {message.kind === "listings" ? (
        <ListingsMessage payload={message.payload} onInspect={onInspect} busy={busy} />
      ) : message.kind === "report" ? (
        <ReportMessage payload={message.payload} />
      ) : (
        <Markdown>{message.text}</Markdown>
      )}
      {message.degraded && (
        <p className="mt-1.5 text-xs text-muted">
          The model was unavailable for this step, so the built-in rules answered.
        </p>
      )}
    </div>
  );
}

function Progress({ steps, workflow }: { steps: StepRun[]; workflow: WorkflowNode[] }) {
  const active = steps.findLast((step) => step.status === "active");
  const name = active
    ? (workflow.find((node) => node.id === active.node)?.label ?? active.node)
    : "Working";
  return (
    <div className="flex items-center gap-2.5 text-sm text-muted">
      <LoaderCircle className="size-4 shrink-0 animate-spin text-accent" aria-hidden />
      <p className="min-w-0 truncate">
        <span className="font-medium text-ink">{name}</span>
        {active?.detail ? ` — ${active.detail}` : "…"}
      </p>
    </div>
  );
}

interface Props {
  messages: Message[];
  steps: StepRun[];
  workflow: WorkflowNode[];
  running: boolean;
  /** Absent once the conversation has ended. */
  onInspect?: (number: number) => void;
}

const NEAR_BOTTOM_PX = 160;

export function Transcript({ messages, steps, workflow, running, onInspect }: Props) {
  const scroller = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);

  // Follow new content only while the reader is at the bottom; scrolling up to
  // re-read something must not be undone by the next event.
  //
  // This has to happen in the commit that adds the content, not after the paint. The
  // browser reports a scroll one frame late, so when two updates land in one frame
  // (rule-based answers arrive that fast), the report of our own scroll would be
  // measured against the content the second update added, and `onScroll` would take
  // the distance for the reader having scrolled up.
  useLayoutEffect(() => {
    const element = scroller.current;
    if (element && pinned.current) element.scrollTo({ top: element.scrollHeight });
  }, [messages, steps, running]);

  const actionable = latestListingsId(messages);

  return (
    <div
      ref={scroller}
      onScroll={(event) => {
        const { scrollHeight, scrollTop, clientHeight } = event.currentTarget;
        pinned.current = scrollHeight - scrollTop - clientHeight < NEAR_BOTTOM_PX;
      }}
      className="min-h-0 flex-1 overflow-y-auto"
    >
      <div
        role="log"
        aria-label="Conversation"
        className="mx-auto flex max-w-3xl flex-col gap-5 px-4 py-6 sm:px-6"
      >
        {messages.map((message) => (
          <Bubble
            key={message.id}
            message={message}
            onInspect={message.id === actionable ? onInspect : undefined}
            busy={running}
          />
        ))}
        {running && (
          <div role="status">
            <Progress steps={steps} workflow={workflow} />
          </div>
        )}
      </div>
    </div>
  );
}
