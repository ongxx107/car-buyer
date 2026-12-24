import { cleanup, fireEvent, render } from "@testing-library/react";
import { useEffect } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Message } from "../api/types";
import { Transcript } from "./Transcript";

const text = (id: string, role: Message["role"], body: string): Message => ({
  id,
  role,
  kind: "text",
  text: body,
  payload: null,
  degraded: false,
});

const greeting = text("m1", "assistant", "Hi! Tell me what you need.");
const question = text("m2", "user", "automatic estate under 20000");
const answer = text("m3", "assistant", "Searching the inventory with those criteria.");

const transcript = (messages: Message[]) => (
  <Transcript messages={messages} steps={[]} workflow={[]} running={false} />
);

/** Reports when React's deferred effects run: after the browser had its turn to paint. */
function AfterPaint({ report }: { report: () => void }) {
  useEffect(() => {
    report();
  });
  return null;
}

const scrollTo = vi.fn();

beforeEach(() => {
  scrollTo.mockClear();
  Element.prototype.scrollTo = scrollTo; // jsdom does not implement element scrolling
});

afterEach(cleanup);

describe("Transcript", () => {
  it("follows new content in the commit that adds it, not after the paint", () => {
    const followsByPaintTime: number[] = [];
    const page = (messages: Message[]) => (
      <>
        <AfterPaint report={() => followsByPaintTime.push(scrollTo.mock.calls.length)} />
        {transcript(messages)}
      </>
    );
    const { rerender } = render(page([greeting]));
    rerender(page([greeting, question]));
    rerender(page([greeting, question, answer]));

    // Had the follow waited for the paint, the browser could report the previous
    // scroll in between, against the taller content, and the view would stop following.
    expect(followsByPaintTime).toEqual([1, 2, 3]);
  });

  it("leaves a reader who scrolled up alone and follows again at the bottom", () => {
    const { container, rerender } = render(transcript([greeting]));
    const scroller = container.firstElementChild as HTMLElement;
    const readerScrollsTo = (scrollTop: number) => {
      Object.defineProperties(scroller, {
        scrollHeight: { value: 2000, configurable: true },
        clientHeight: { value: 600, configurable: true },
        scrollTop: { value: scrollTop, configurable: true },
      });
      fireEvent.scroll(scroller);
    };

    readerScrollsTo(500); // 900 px above the bottom
    scrollTo.mockClear();
    rerender(transcript([greeting, question]));
    expect(scrollTo).not.toHaveBeenCalled();

    readerScrollsTo(1300); // within reach of the bottom again
    rerender(transcript([greeting, question, answer]));
    expect(scrollTo).toHaveBeenCalledOnce();
  });
});
