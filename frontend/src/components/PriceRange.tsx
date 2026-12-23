import type { MarketContext } from "../api/types";
import { eur, label } from "../lib/format";

interface Props {
  price: number;
  market: MarketContext;
  fuelType: string;
  model: string;
}

/** Fewer comparables than this and a median says little; the backend uses the same bar. */
const MIN_COMPARABLES = 3;

/** Where this car's price sits among comparable listings (same model and fuel, ±2 years). */
export function PriceRange({ price, market, fuelType, model }: Props) {
  const { comparable_count, median_price_eur, min_price_eur, max_price_eur } = market;
  if (
    comparable_count < MIN_COMPARABLES ||
    median_price_eur === null ||
    min_price_eur === null ||
    max_price_eur === null
  ) {
    return null;
  }

  // The car itself is not among the comparables, so it can sit outside their range.
  const low = Math.min(min_price_eur, price);
  const high = Math.max(max_price_eur, price);
  const position = (value: number) => (high === low ? 50 : ((value - low) / (high - low)) * 100);

  const delta = Math.round(((price - median_price_eur) / median_price_eur) * 100);
  const verdict =
    delta === 0 ? "at the median" : `${Math.abs(delta)}% ${delta < 0 ? "below" : "above"} the median`;
  const peers = `${comparable_count} comparable ${label(fuelType).toLowerCase()} ${model} listings`;

  return (
    <figure
      className="rounded-xl bg-sunken px-4 py-3"
      role="img"
      aria-label={`Price ${eur(price)}, ${verdict} of ${peers} (${eur(min_price_eur)} to ${eur(max_price_eur)}, median ${eur(median_price_eur)}).`}
    >
      <figcaption className="flex flex-wrap items-baseline justify-between gap-x-3 text-sm">
        <span className="font-medium text-ink">
          {eur(price)} <span className="font-normal text-muted">— {verdict}</span>
        </span>
        <span className="text-xs text-muted">{peers}</span>
      </figcaption>

      <div className="relative mt-4 h-1.5 rounded-full bg-line" aria-hidden>
        <span
          className="absolute -top-1 h-3.5 w-0.5 -translate-x-1/2 rounded bg-muted"
          style={{ left: `${position(median_price_eur)}%` }}
        />
        <span
          className="absolute top-1/2 size-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-accent ring-2 ring-sunken"
          style={{ left: `${position(price)}%` }}
        />
      </div>

      <div className="mt-2 flex justify-between text-xs tabular-nums text-muted" aria-hidden>
        <span>{eur(low)}</span>
        <span>median {eur(median_price_eur)}</span>
        <span>{eur(high)}</span>
      </div>
    </figure>
  );
}
