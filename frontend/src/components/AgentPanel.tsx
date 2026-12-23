import { Check, LoaderCircle } from "lucide-react";
import type { ReactNode } from "react";
import type { AgentView, Meta } from "../api/types";
import { count } from "../lib/format";
import { nodeActivity, type StepRun } from "../state/conversation";

function Section({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <section className="border-b border-line px-5 py-5 last:border-b-0">
      <h2 className="text-xs font-semibold uppercase tracking-wide text-muted">{title}</h2>
      {hint && <p className="mt-1 text-xs text-muted">{hint}</p>}
      <div className="mt-3">{children}</div>
    </section>
  );
}

function Workflow({ meta, steps }: { meta: Meta; steps: StepRun[] }) {
  return (
    <ol className="space-y-2.5">
      {meta.workflow.map((node) => {
        const activity = nodeActivity(steps, node.id);
        return (
          <li key={node.id} className="flex gap-2.5 text-sm">
            <span className="mt-0.5 grid size-4 shrink-0 place-items-center" aria-hidden>
              {activity.status === "active" ? (
                <LoaderCircle className="size-4 animate-spin text-accent" />
              ) : activity.status === "done" ? (
                <Check className="size-4 text-accent" strokeWidth={2.5} />
              ) : (
                <span className="size-1.5 rounded-full bg-line" />
              )}
            </span>
            <div className="min-w-0">
              <p className={activity.status === "idle" ? "text-muted" : "font-medium text-ink"}>
                {node.label}
                {activity.visits > 1 && (
                  <span className="ml-1.5 font-normal text-muted">×{activity.visits}</span>
                )}
                <span className="sr-only">
                  {activity.status === "active"
                    ? " (in progress)"
                    : activity.status === "done"
                      ? " (done)"
                      : " (not visited)"}
                </span>
              </p>
              {activity.detail && (
                <p className="mt-0.5 line-clamp-2 text-xs text-muted">{activity.detail}</p>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

interface Props {
  meta: Meta | undefined;
  view: AgentView;
  steps: StepRun[];
}

/** What the agent has understood and what its graph is doing, next to the conversation. */
export function AgentPanel({ meta, view, steps }: Props) {
  return (
    <div>
      <Section
        title="Workflow"
        hint="The LangGraph nodes the last message travelled through."
      >
        {meta ? (
          <Workflow meta={meta} steps={steps} />
        ) : (
          <p className="text-sm text-muted">Loading…</p>
        )}
      </Section>

      <Section title="What I understood">
        {view.needs.length > 0 ? (
          <ul className="list-disc space-y-1 pl-4 text-sm marker:text-muted">
            {view.needs.map((need) => (
              <li key={need}>{need}</li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted">Nothing yet. Tell the assistant what you need.</p>
        )}
      </Section>

      <Section title="Search filters">
        {view.filters.length > 0 ? (
          <>
            <ul className="flex flex-wrap gap-1.5">
              {view.filters.map((chip) => (
                <li
                  key={`${chip.key}:${chip.label}`}
                  className="rounded-md bg-accent-soft px-2 py-1 text-xs font-medium text-accent"
                >
                  {chip.label}
                </li>
              ))}
            </ul>
            {view.relaxations.length > 0 && (
              <p className="mt-3 rounded-lg bg-warn-soft px-3 py-2 text-xs text-warn">
                Loosened to find matches: {view.relaxations.join("; ")}.
              </p>
            )}
            {view.total_matches !== null && (
              <p className="mt-3 text-sm tabular-nums text-muted">
                {count(view.total_matches)} {view.total_matches === 1 ? "match" : "matches"}
              </p>
            )}
          </>
        ) : (
          <p className="text-sm text-muted">No search has run yet.</p>
        )}
      </Section>

      {meta && (
        <Section title="Engine">
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
            <dt className="text-muted">Reasoning</dt>
            <dd>{meta.brain.mode === "claude" ? "Claude" : "Built-in rules (offline)"}</dd>
            {meta.brain.model && (
              <>
                <dt className="text-muted">Model</dt>
                <dd className="break-all">{meta.brain.model}</dd>
              </>
            )}
            <dt className="text-muted">Web research</dt>
            <dd>{meta.web_search ? "On" : "Off"}</dd>
            <dt className="text-muted">Inventory</dt>
            <dd className="tabular-nums">
              {count(meta.inventory_size)} listings, {meta.makes} makes
            </dd>
          </dl>
          {meta.brain.note && <p className="mt-3 text-xs text-muted">{meta.brain.note}</p>}
          <p className="mt-3 text-xs text-muted">
            The inventory is synthetic demo data. No listing here is a real offer.
          </p>
        </Section>
      )}
    </div>
  );
}
