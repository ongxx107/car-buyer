const EUR = new Intl.NumberFormat("en-IE", {
  style: "currency",
  currency: "EUR",
  maximumFractionDigits: 0,
});
const NUMBER = new Intl.NumberFormat("en-IE");

export const eur = (amount: number) => EUR.format(amount);
export const km = (distance: number) => `${NUMBER.format(distance)} km`;
export const count = (value: number) => NUMBER.format(value);

/** Metric horsepower, the figure German listings quote next to kW. */
export const ps = (kw: number) => Math.round(kw * 1.35962);

const LABELS: Record<string, string> = {
  // fuel
  petrol: "Petrol",
  diesel: "Diesel",
  hybrid: "Hybrid",
  plug_in_hybrid: "Plug-in hybrid",
  electric: "Electric",
  // gearbox
  manual: "Manual",
  automatic: "Automatic",
  // body
  hatchback: "Hatchback",
  sedan: "Saloon",
  estate: "Estate",
  suv: "SUV",
  coupe: "Coupé",
  convertible: "Convertible",
  van: "Van",
  // drivetrain
  fwd: "Front-wheel drive",
  rwd: "Rear-wheel drive",
  awd: "All-wheel drive",
  // equipment
  navigation: "Navigation",
  heated_seats: "Heated seats",
  parking_sensors: "Parking sensors",
  rear_camera: "Rear camera",
  adaptive_cruise: "Adaptive cruise control",
  carplay: "Apple CarPlay / Android Auto",
  led_headlights: "LED headlights",
  panoramic_roof: "Panoramic roof",
  leather_seats: "Leather seats",
  tow_bar: "Tow bar",
  keyless_entry: "Keyless entry",
  lane_assist: "Lane assist",
  heat_pump: "Heat pump",
  isofix: "Isofix",
};

/** Human label for one of the backend's enum values; unknown values are shown tidied up. */
export function label(value: string): string {
  const known = LABELS[value];
  if (known) return known;
  const words = value.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function hostname(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

/** Only http(s) links from search results are rendered as links. */
export function safeHref(url: string): string | undefined {
  try {
    const { protocol } = new URL(url);
    return protocol === "https:" || protocol === "http:" ? url : undefined;
  } catch {
    return undefined;
  }
}

const RELATIVE = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

export function timeAgo(iso: string, now: number = Date.now()): string {
  const seconds = Math.round((new Date(iso).getTime() - now) / 1000);
  const units: [Intl.RelativeTimeFormatUnit, number][] = [
    ["day", 86_400],
    ["hour", 3_600],
    ["minute", 60],
  ];
  for (const [unit, size] of units) {
    if (Math.abs(seconds) >= size) return RELATIVE.format(Math.round(seconds / size), unit);
  }
  return "just now";
}
