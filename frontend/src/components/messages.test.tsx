import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Listing, ReportPayload } from "../api/types";
import { ListingsMessage } from "./ListingsMessage";
import { ReportMessage } from "./ReportMessage";

afterEach(cleanup);

const listing: Listing = {
  id: "inv-00001",
  title: "2022 Hyundai Kona Elektro Trend",
  make: "Hyundai",
  model: "Kona",
  variant: "Elektro Trend",
  year: 2022,
  price_eur: 23090,
  mileage_km: 29900,
  fuel_type: "electric",
  transmission: "automatic",
  body_type: "suv",
  drivetrain: "fwd",
  power_kw: 150,
  seats: 5,
  doors: 5,
  color: "Grey",
  features: ["heat_pump"],
  electric_range_km: 484,
  owners: 1,
  accident_free: true,
  seller_type: "dealer",
  seller_name: "Autohaus Beispiel",
  city: "Munich",
  description: "Well kept.",
  listed_at: "2026-11-01T08:00:00Z",
};

describe("ListingsMessage", () => {
  const payload = {
    summary: "6 listings match.",
    items: [{ number: 1, listing, reason: "Under budget." }],
    total: 6,
    relaxations: ["searched all of Germany, not only Munich"],
    notes: [],
  };

  it("says which constraint was loosened and how many matches are not shown", () => {
    render(<ListingsMessage payload={payload} />);
    expect(screen.getByText(/searched all of Germany/)).toBeTruthy();
    expect(screen.getByText(/Showing 1 of 6 matches/)).toBeTruthy();
    expect(screen.getByText("€23,090")).toBeTruthy();
  });

  it("asks for a listing by its number, and offers no button on a read-only list", () => {
    const onInspect = vi.fn();
    const { rerender } = render(<ListingsMessage payload={payload} onInspect={onInspect} />);
    fireEvent.click(screen.getByRole("button", { name: /check this car/i }));
    expect(onInspect).toHaveBeenCalledWith(1);

    rerender(<ListingsMessage payload={payload} />);
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("ReportMessage", () => {
  const payload: ReportPayload = {
    number: 2,
    listing,
    report: {
      verdict: "A solid candidate.",
      strengths: ["One previous owner"],
      concerns: [],
      known_issues: [{ claim: "Reduction gear noise on early cars", source_numbers: [1] }],
      questions_for_seller: ["Is there a battery health certificate?"],
      evidence_gaps: ["Battery state of health is not in the listing"],
    },
    market: {
      comparable_count: 12,
      median_price_eur: 22240,
      median_mileage_km: 40000,
      min_price_eur: 17390,
      max_price_eur: 27900,
    },
    sources: [
      { n: 1, title: "Kona reliability", url: "https://example.org/kona", snippet: "…" },
      { n: 2, title: "Sketchy", url: "javascript:alert(1)", snippet: "…" },
    ],
    web_search: true,
  };

  it("links a cited claim to its source and shows what could not be verified", () => {
    render(<ReportMessage payload={payload} />);
    const citation = screen.getByRole("link", { name: "1" });
    expect(citation.getAttribute("href")).toBe("https://example.org/kona");
    expect(citation.getAttribute("rel")).toContain("noopener");
    expect(screen.getByText("Battery state of health is not in the listing")).toBeTruthy();
  });

  it("never turns a non-http source URL into a link", () => {
    render(<ReportMessage payload={payload} />);
    const hrefs = screen.getAllByRole("link").map((link) => link.getAttribute("href"));
    expect(hrefs).not.toContain("javascript:alert(1)");
  });

  it("places the price against comparable listings", () => {
    render(<ReportMessage payload={payload} />);
    expect(screen.getByRole("img").getAttribute("aria-label")).toContain("4% above the median");
  });

  it("explains an empty source list instead of leaving a gap", () => {
    render(<ReportMessage payload={{ ...payload, sources: [], web_search: false }} />);
    expect(screen.getByText(/Web research is switched off/)).toBeTruthy();
  });
});
