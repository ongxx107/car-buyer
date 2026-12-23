import { Info } from "lucide-react";
import type { ListingsPayload } from "../api/types";
import { count } from "../lib/format";
import { ListingCard } from "./ListingCard";

interface Props {
  payload: ListingsPayload;
  onInspect?: (number: number) => void;
  busy?: boolean;
}

export function ListingsMessage({ payload, onInspect, busy }: Props) {
  const { summary, items, total, relaxations, notes } = payload;
  const caveats = [
    ...(relaxations.length > 0
      ? [`Nothing matched exactly, so I ${relaxations.join("; ")}.`]
      : []),
    ...notes.map((note) => `${note}.`),
  ];

  return (
    <div className="space-y-3">
      {caveats.length > 0 && (
        <div className="flex gap-2 rounded-xl bg-warn-soft px-3.5 py-2.5 text-sm text-warn">
          <Info className="mt-0.5 size-4 shrink-0" aria-hidden />
          <div className="space-y-1">
            {caveats.map((caveat) => (
              <p key={caveat}>{caveat}</p>
            ))}
          </div>
        </div>
      )}

      <p className="leading-relaxed">{summary}</p>

      <ol className="space-y-2.5">
        {items.map((item) => (
          <ListingCard key={item.listing.id} item={item} onInspect={onInspect} busy={busy} />
        ))}
      </ol>

      {total > items.length && (
        <p className="text-sm text-muted">
          Showing {items.length} of {count(total)} matches. Narrow it down, or ask for a
          different order (cheapest, lowest mileage, newest).
        </p>
      )}
    </div>
  );
}
