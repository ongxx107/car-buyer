import { describe, expect, it } from "vitest";
import { createSseParser, type ServerEvent } from "./sse";

function collect() {
  const events: ServerEvent[] = [];
  return { events, parser: createSseParser((event) => events.push(event)) };
}

describe("createSseParser", () => {
  it("emits one event per blank-line-terminated block", () => {
    const { events, parser } = collect();
    parser.push('event: step\ndata: {"node":"understand"}\n\nevent: done\ndata: {}\n\n');
    expect(events).toEqual([
      { name: "step", data: '{"node":"understand"}' },
      { name: "done", data: "{}" },
    ]);
  });

  it("reassembles an event split across network chunks at any position", () => {
    const stream = 'event: message\ndata: {"text":"Grüße — €21,390"}\n\nevent: done\ndata: {}\n\n';
    for (let cut = 1; cut < stream.length; cut++) {
      const { events, parser } = collect();
      parser.push(stream.slice(0, cut));
      parser.push(stream.slice(cut));
      expect(events.map((event) => event.name)).toEqual(["message", "done"]);
      expect(JSON.parse(events[0]!.data)).toEqual({ text: "Grüße — €21,390" });
    }
  });

  it("holds an event back until it is complete", () => {
    const { events, parser } = collect();
    parser.push("event: step\ndata: {}");
    expect(events).toEqual([]);
    parser.push("\n\n");
    expect(events).toHaveLength(1);
  });

  it("drops an event the stream never finished", () => {
    const { events, parser } = collect();
    parser.push('event: done\ndata: {"half":');
    parser.end();
    parser.push("\n\n");
    expect(events).toEqual([]);
  });

  it("joins multi-line data, accepts CRLF, and ignores comments", () => {
    const { events, parser } = collect();
    parser.push(": keep-alive\r\n\r\nevent: note\r\ndata: one\r\ndata: two\r\n\r\n");
    expect(events).toEqual([{ name: "note", data: "one\ntwo" }]);
  });

  it("names an event without an event field 'message'", () => {
    const { events, parser } = collect();
    parser.push("data:no-space\n\n");
    expect(events).toEqual([{ name: "message", data: "no-space" }]);
  });
});
