import { describe, expect, it } from "vitest";
import { eur, hostname, km, label, ps, safeHref, timeAgo } from "./format";

describe("format", () => {
  it("formats money and distance without decimals", () => {
    expect(eur(21390)).toBe("€21,390");
    expect(km(29400)).toBe("29,400 km");
  });

  it("converts kW to metric horsepower", () => {
    expect(ps(110)).toBe(150);
  });

  it("labels known enum values and tidies unknown ones", () => {
    expect(label("plug_in_hybrid")).toBe("Plug-in hybrid");
    expect(label("some_new_value")).toBe("Some new value");
  });

  it("only lets http(s) URLs become links", () => {
    expect(safeHref("https://example.org/a")).toBe("https://example.org/a");
    expect(safeHref("javascript:alert(1)")).toBeUndefined();
    expect(safeHref("not a url")).toBeUndefined();
    expect(hostname("https://www.example.org/a?b")).toBe("example.org");
  });

  it("describes how long ago something happened", () => {
    const now = Date.parse("2026-12-23T12:00:00Z");
    expect(timeAgo("2026-12-23T11:59:40Z", now)).toBe("just now");
    expect(timeAgo("2026-12-23T11:15:00Z", now)).toBe("45 minutes ago");
    expect(timeAgo("2026-12-22T12:00:00Z", now)).toBe("yesterday");
  });
});
