import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

vi.mock("./api/client", () => ({
  api: { meta: () => new Promise(() => {}), sessions: () => Promise.resolve([]) },
}));

vi.mock("./state/useConversation", async () => {
  const { initialConversation } = await import("./state/conversation");
  const state = { ...initialConversation, phase: "ready", sessionId: "session-1" };
  return {
    useConversation: () => ({
      state,
      send: vi.fn(),
      newChat: vi.fn(),
      open: vi.fn(),
      retry: vi.fn(),
    }),
  };
});

/** Stands in for the `lg` media query: narrow at first, `widen()` makes it match. */
function stubScreenWidth() {
  const listeners = new Set<() => void>();
  const query = {
    matches: false,
    addEventListener: (_type: string, listener: () => void) => void listeners.add(listener),
    removeEventListener: (_type: string, listener: () => void) => void listeners.delete(listener),
  };
  vi.stubGlobal("matchMedia", () => query);
  return {
    listeners,
    widen() {
      query.matches = true;
      listeners.forEach((listener) => listener());
    },
  };
}

beforeEach(() => {
  // jsdom implements neither element scrolling nor the methods of <dialog>.
  Element.prototype.scrollTo = vi.fn();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("App", () => {
  it("closes the agent sheet when the screen becomes wide enough for the side panel", () => {
    const screenWidth = stubScreenWidth();
    const { container, unmount } = render(
      <QueryClientProvider client={new QueryClient()}>
        <App />
      </QueryClientProvider>,
    );
    const sheet = container.querySelector("dialog")!;
    sheet.showModal = vi.fn();
    sheet.close = vi.fn();

    fireEvent.click(screen.getByRole("button", { name: "Show what the agent is doing" }));
    expect(sheet.showModal).toHaveBeenCalledOnce();
    expect(sheet.close).not.toHaveBeenCalled();

    // A sheet that stayed open here would be a modal over a page that looks usable.
    screenWidth.widen();
    expect(sheet.close).toHaveBeenCalledOnce();

    unmount();
    expect(screenWidth.listeners.size).toBe(0);
  });
});
