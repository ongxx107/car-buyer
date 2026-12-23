import { ArrowRight, BatteryCharging, Fuel, Gauge, MapPin, TriangleAlert, Zap } from "lucide-react";
import type { ReactNode } from "react";
import type { RankedListing } from "../api/types";
import { eur, km, label, ps } from "../lib/format";

function Spec({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <span className="text-muted [&>svg]:size-3.5" aria-hidden>
        {icon}
      </span>
      {children}
    </span>
  );
}

interface Props {
  item: RankedListing;
  /** Set only for the list the agent currently has "on screen"; older lists are read-only. */
  onInspect?: (number: number) => void;
  /** The agent is working: the action stays visible but cannot be used. */
  busy?: boolean;
}

export function ListingCard({ item, onInspect, busy = false }: Props) {
  const { number, listing, reason } = item;
  return (
    <li className="rounded-xl border border-line bg-surface p-4 shadow-xs">
      <div className="flex items-start gap-3">
        <span
          className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-full bg-accent-soft text-xs font-semibold text-accent"
          aria-label={`Listing ${number}`}
        >
          {number}
        </span>

        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5">
            <h3 className="font-semibold text-ink">{listing.title}</h3>
            <p className="text-lg font-semibold tabular-nums text-ink">{eur(listing.price_eur)}</p>
          </div>

          <p className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-sm text-ink">
            <Spec icon={<Gauge />}>{km(listing.mileage_km)}</Spec>
            <Spec icon={<Fuel />}>
              {label(listing.fuel_type)} · {label(listing.transmission)}
            </Spec>
            <Spec icon={<Zap />}>
              {listing.power_kw} kW ({ps(listing.power_kw)} PS)
            </Spec>
            {listing.electric_range_km !== null && (
              <Spec icon={<BatteryCharging />}>{km(listing.electric_range_km)} range</Spec>
            )}
            <Spec icon={<MapPin />}>
              {listing.city} · {listing.seller_type === "dealer" ? "Dealer" : "Private seller"}
            </Spec>
          </p>

          {!listing.accident_free && (
            <p className="mt-2 inline-flex items-center gap-1.5 rounded-md bg-warn-soft px-2 py-0.5 text-xs font-medium text-warn">
              <TriangleAlert className="size-3.5" aria-hidden />
              Repaired accident damage
            </p>
          )}

          <p className="mt-2.5 border-l-2 border-accent/40 pl-3 text-sm text-muted">{reason}</p>

          {onInspect && (
            <button
              type="button"
              disabled={busy}
              onClick={() => onInspect(number)}
              className="mt-3 inline-flex items-center gap-1.5 rounded-lg border border-line px-3 py-1.5 text-sm font-medium text-accent transition-colors enabled:hover:border-accent enabled:hover:bg-accent-soft disabled:opacity-50"
            >
              Check this car
              <ArrowRight className="size-4" aria-hidden />
            </button>
          )}
        </div>
      </div>
    </li>
  );
}
