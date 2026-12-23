/** Shapes exchanged with the backend (mirrors backend/app/api/dto.py). */

export interface Listing {
  id: string;
  title: string;
  make: string;
  model: string;
  variant: string;
  year: number;
  price_eur: number;
  mileage_km: number;
  fuel_type: string;
  transmission: string;
  body_type: string;
  drivetrain: string;
  power_kw: number;
  seats: number;
  doors: number;
  color: string;
  features: string[];
  electric_range_km: number | null;
  owners: number;
  accident_free: boolean;
  seller_type: "dealer" | "private";
  seller_name: string;
  city: string;
  description: string;
  listed_at: string;
}

export interface RankedListing {
  number: number;
  listing: Listing;
  reason: string;
}

export interface ListingsPayload {
  summary: string;
  items: RankedListing[];
  total: number;
  relaxations: string[];
  notes: string[];
}

export interface Evidence {
  n: number;
  title: string;
  url: string;
  snippet: string;
}

export interface SourcedClaim {
  claim: string;
  source_numbers: number[];
}

export interface ListingReport {
  verdict: string;
  strengths: string[];
  concerns: string[];
  known_issues: SourcedClaim[];
  questions_for_seller: string[];
  evidence_gaps: string[];
}

export interface MarketContext {
  comparable_count: number;
  median_price_eur: number | null;
  median_mileage_km: number | null;
  min_price_eur: number | null;
  max_price_eur: number | null;
}

export interface ReportPayload {
  number: number;
  listing: Listing;
  report: ListingReport;
  market: MarketContext;
  sources: Evidence[];
  web_search: boolean;
}

interface MessageBase {
  id: string;
  role: "user" | "assistant";
  text: string;
  /** True when the model failed and the built-in rules produced this message. */
  degraded: boolean;
}

export type Message =
  | (MessageBase & { kind: "text"; payload: null })
  | (MessageBase & { kind: "listings"; payload: ListingsPayload })
  | (MessageBase & { kind: "report"; payload: ReportPayload });

export interface FilterChip {
  key: string;
  label: string;
}

/** The parts of the agent's state shown next to the conversation. */
export interface AgentView {
  needs: string[];
  filters: FilterChip[];
  relaxations: string[];
  total_matches: number | null;
}

export type SessionStatus = "awaiting_user" | "running" | "ended";

export interface SessionSnapshot extends AgentView {
  id: string;
  status: SessionStatus;
  messages: Message[];
}

export interface SessionSummary {
  id: string;
  title: string | null;
  status: "active" | "ended";
  updated_at: string;
}

export interface WorkflowNode {
  id: string;
  label: string;
}

export interface Meta {
  brain: { mode: "claude" | "offline"; model: string | null; note: string | null };
  web_search: boolean;
  inventory_size: number;
  makes: number;
  workflow: WorkflowNode[];
  mermaid: string;
}

/** Events of the Server-Sent Events stream that answers a posted message. */
export type TurnEvent =
  | { name: "step"; data: { node: string; label: string; detail: string | null } }
  | { name: "step_done"; data: { node: string } }
  | { name: "message"; data: Message }
  | { name: "state"; data: Partial<AgentView> }
  | { name: "notice"; data: { text: string } }
  | { name: "done"; data: SessionSnapshot }
  | { name: "error"; data: { message: string } };
