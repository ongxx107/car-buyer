import { CircleCheck, CircleHelp, ExternalLink, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import type { Evidence, ReportPayload } from "../api/types";
import { eur, hostname, km, label, ps, safeHref } from "../lib/format";
import { PriceRange } from "./PriceRange";

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h4 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted">{title}</h4>
      {children}
    </section>
  );
}

function Points({ items, icon }: { items: string[]; icon: ReactNode }) {
  return (
    <ul className="space-y-1.5 text-sm">
      {items.map((item) => (
        <li key={item} className="flex gap-2">
          <span className="mt-0.5 shrink-0 [&>svg]:size-4" aria-hidden>
            {icon}
          </span>
          <span>{item}</span>
        </li>
      ))}
    </ul>
  );
}

function Citation({ n, sources }: { n: number; sources: Evidence[] }) {
  const source = sources.find((item) => item.n === n);
  const href = source ? safeHref(source.url) : undefined;
  const style =
    "ml-1 inline-block rounded bg-accent-soft px-1.5 text-xs font-medium tabular-nums text-accent";
  return href ? (
    <a href={href} target="_blank" rel="noopener noreferrer" title={source?.title} className={style}>
      {n}
    </a>
  ) : (
    <span className={style}>{n}</span>
  );
}

export function ReportMessage({ payload }: { payload: ReportPayload }) {
  const { number, listing, report, market, sources, web_search } = payload;
  const specs: [string, string][] = [
    ["Mileage", km(listing.mileage_km)],
    ["Fuel", label(listing.fuel_type)],
    ["Gearbox", label(listing.transmission)],
    ["Power", `${listing.power_kw} kW (${ps(listing.power_kw)} PS)`],
    ["Drive", label(listing.drivetrain)],
    ["Body", `${label(listing.body_type)}, ${listing.seats} seats`],
    ...(listing.electric_range_km !== null
      ? ([["Electric range", km(listing.electric_range_km)]] as [string, string][])
      : []),
    ["Owners", String(listing.owners)],
    ["Accident history", listing.accident_free ? "Accident-free" : "Repaired damage"],
    ["Colour", listing.color],
    ["Seller", `${listing.seller_name} (${listing.seller_type}), ${listing.city}`],
  ];

  return (
    <article className="overflow-hidden rounded-xl border border-line bg-surface shadow-xs">
      <header className="border-b border-line px-5 py-4">
        <p className="text-xs font-semibold uppercase tracking-wide text-accent">
          Report · listing {number}
        </p>
        <div className="mt-1 flex flex-wrap items-baseline justify-between gap-x-4">
          <h3 className="text-lg font-semibold">{listing.title}</h3>
          <p className="text-lg font-semibold tabular-nums">{eur(listing.price_eur)}</p>
        </div>
      </header>

      <div className="space-y-5 px-5 py-4">
        <p className="leading-relaxed">{report.verdict}</p>

        <PriceRange
          price={listing.price_eur}
          market={market}
          fuelType={listing.fuel_type}
          model={listing.model}
        />

        {(report.strengths.length > 0 || report.concerns.length > 0) && (
          <div
            className={`grid gap-5 ${
              report.strengths.length > 0 && report.concerns.length > 0 ? "sm:grid-cols-2" : ""
            }`}
          >
            {report.strengths.length > 0 && (
              <Section title="Strengths">
                <Points items={report.strengths} icon={<CircleCheck className="text-good" />} />
              </Section>
            )}
            {report.concerns.length > 0 && (
              <Section title="Concerns">
                <Points items={report.concerns} icon={<TriangleAlert className="text-warn" />} />
              </Section>
            )}
          </div>
        )}

        {report.known_issues.length > 0 && (
          <Section title="Known issues for this model">
            <ul className="space-y-1.5 text-sm">
              {report.known_issues.map((issue) => (
                <li key={issue.claim}>
                  {issue.claim}
                  {issue.source_numbers.map((n) => (
                    <Citation key={n} n={n} sources={sources} />
                  ))}
                </li>
              ))}
            </ul>
          </Section>
        )}

        {report.questions_for_seller.length > 0 && (
          <Section title="Ask the seller">
            <ul className="list-disc space-y-1 pl-5 text-sm">
              {report.questions_for_seller.map((question) => (
                <li key={question}>{question}</li>
              ))}
            </ul>
          </Section>
        )}

        {report.evidence_gaps.length > 0 && (
          <Section title="Could not be verified">
            <div className="rounded-lg border border-dashed border-line px-3 py-2.5 text-muted">
              <Points items={report.evidence_gaps} icon={<CircleHelp />} />
            </div>
          </Section>
        )}

        <Section title="Sources">
          {sources.length > 0 ? (
            <ol className="space-y-1.5 text-sm">
              {sources.map((source) => (
                <li key={source.n} className="flex gap-2">
                  <span className="shrink-0 tabular-nums text-muted">{source.n}.</span>
                  <span className="min-w-0">
                    <a
                      href={safeHref(source.url)}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex max-w-full items-baseline gap-1 text-accent underline-offset-2 hover:underline"
                    >
                      <span className="truncate">{source.title || hostname(source.url)}</span>
                      <ExternalLink className="size-3 shrink-0 self-center" aria-hidden />
                    </a>
                    <span className="block text-xs text-muted">{hostname(source.url)}</span>
                  </span>
                </li>
              ))}
            </ol>
          ) : (
            <p className="text-sm text-muted">
              {web_search
                ? "The web search returned nothing for this model, so the report rests on the listing data alone."
                : "Web research is switched off, so the report rests on the listing data alone."}
            </p>
          )}
        </Section>

        <details className="group rounded-lg bg-sunken px-4 py-2.5 text-sm">
          <summary className="font-medium marker:text-muted">Vehicle details</summary>
          <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5">
            {specs.map(([name, value]) => (
              <div key={name} className="contents">
                <dt className="text-muted">{name}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          {listing.features.length > 0 && (
            <ul className="mt-3 flex flex-wrap gap-1.5">
              {listing.features.map((feature) => (
                <li key={feature} className="rounded-md bg-surface px-2 py-0.5 text-xs">
                  {label(feature)}
                </li>
              ))}
            </ul>
          )}
          <p className="mt-3 text-muted">{listing.description}</p>
        </details>
      </div>
    </article>
  );
}
