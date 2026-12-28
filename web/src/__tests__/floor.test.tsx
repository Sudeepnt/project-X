import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Board, type BoardColumn } from "@/components/floor/board";
import type { FloorAgent, OurPerson, Room, WorkCard } from "@/components/floor/data";
import { departmentOf } from "@/components/floor/marks";
import { lineOf, whereabouts } from "@/components/floor/parts";
import { columnsOf, easyYes } from "@/components/floor/room";
import { Screens } from "@/components/floor/screens";
import { YesToAll } from "@/hubs/live/yes";
import { shortAgo } from "@/lib/format";

const ago = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();
const card = (key: string, more: Partial<WorkCard> = {}): WorkCard => ({
  key,
  title: `Card ${key}`,
  agent: "ops.support",
  agent_title: "Help desk",
  step: "Being worked on",
  at: ago(5),
  when: "since",
  late: false,
  waits: false,
  done: null,
  of: null,
  person: null,
  decision_id: null,
  can_yes: false,
  ...more,
});
const agent = (more: Partial<FloorAgent> = {}): FloorAgent => ({
  key: "ops.support",
  title: "Help desk",
  state: "working",
  now: false,
  line: "Answering",
  at: null,
  needs_you: 0,
  with_us: 0,
  in_hand: 1,
  done_today: 0,
  ...more,
});
const room = (columns: Partial<Room["columns"]>, totals: Partial<Room["totals"]> = {}) =>
  ({
    columns: { next: [], working: [], with_us: [], needs_you: [], done: [], ...columns },
    totals: { next: 0, working: 0, with_us: 0, needs_you: 0, done: 0, outside: 0, ...totals },
  }) as Pick<Room, "columns" | "totals">;
const wrap = (children: ReactNode) => <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>;

describe("the words of the live view", () => {
  it("says how long ago in a word or two", () => {
    expect([0, 12, 200, 60 * 25, 60 * 24 * 5].map((m) => shortAgo(ago(m)))).toEqual([
      "now",
      "12 min",
      "3 h",
      "1 day",
      "5 days",
    ]);
  });

  it("says when something was, but not of what runs now", () => {
    expect(lineOf({ line: "Read your calendar", at: ago(120), now: false })).toBe("Read your calendar, 2 hours ago");
    expect(lineOf({ line: "Reading your calendar", at: ago(0), now: true })).toBe("Reading your calendar");
  });

  it("says where a person is, and never guesses", () => {
    const p = { here: false, last_here: null, away: false } as Pick<OurPerson, "here" | "last_here" | "away">;
    expect(whereabouts(p)).toBe("Not here yet");
    expect(whereabouts({ ...p, here: true })).toBe("Here now");
    expect(whereabouts({ ...p, here: true, away: true })).toBe("Away");
    expect(whereabouts({ ...p, last_here: ago(180) })).toBe("Last here 3 hours ago");
  });

  it("knows the department of the few agents whose key starts with another word", () => {
    expect(["success.health", "admin.travel", "assistant", "gtm.ads"].map(departmentOf)).toEqual([
      "ops",
      "legal",
      "spine",
      "gtm",
    ]);
  });
});

describe("the columns of a department", () => {
  beforeEach(() => {
    // A wide screen, for someone who asked their device for less motion.
    vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener: () => {}, removeEventListener: () => {} }));
  });
  afterEach(() => vi.unstubAllGlobals());

  const r = room(
    {
      working: [card("a"), card("b", { waits: true }), card("c", { agent: "ops.delivery" })],
      done: [card("d"), card("e", { earlier: true })],
      needs_you: [card("f", { can_yes: true, decision_id: "f" }), card("g", { decision_id: "g" })],
    },
    { working: 2, outside: 1, needs_you: 46, done: 1 },
  );
  const by = (cols: BoardColumn[]) => Object.fromEntries(cols.map((c) => [c.id, c]));

  it("counts what waits for a customer apart from what is being worked on", () => {
    const { working, needs_you } = by(columnsOf(r, null));
    expect([working?.total, working?.outside, needs_you?.total]).toEqual([2, 1, 46]);
  });

  it("shows one agent's cards with that agent's own counts", () => {
    const { working, needs_you, done } = by(columnsOf(r, agent({ needs_you: 26, done_today: 1 })));
    expect(working?.cards.map((c) => c.key)).toEqual(["a", "b"]);
    expect([working?.total, working?.outside, needs_you?.total, done?.total]).toEqual([1, 1, 26, 1]);
  });

  it("offers one yes only for plain cards", () => {
    expect(easyYes(r.columns.needs_you).map((c) => c.key)).toEqual(["f"]);
  });

  it("names what waits for others and what was done before today", () => {
    render(<Board columns={columnsOf(r, null)} asOf={1} opens={() => null} />);
    const working = screen.getByRole("region", { name: "Working: 2" });
    expect(within(working).getByText("Waiting for others: 1")).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Done today: 1" })).getByText("Earlier")).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Needs you: 46" })).getByText("And 44 more")).toBeTruthy();
  });

  it("draws a bar only where the steps can be counted or it runs this moment", () => {
    const cards = [card("half", { done: 2, of: 4 }), card("live", { live: true }), card("still")];
    const { container } = render(
      <Board columns={[{ id: "w", title: "W", empty: "", total: 3, cards }]} asOf={1} opens={() => null} />,
    );
    expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("2");
    expect(container.querySelectorAll('[class*="animate-sweep"]')).toHaveLength(1);
  });

  it("opens a card that leads somewhere", () => {
    const onClick = vi.fn();
    render(
      <Board
        columns={[{ id: "w", title: "W", empty: "", total: 1, cards: [card("x")] }]}
        asOf={1}
        opens={() => ({ onClick })}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /Card x/ }));
    expect(onClick).toHaveBeenCalled();
  });

  it("keeps the buttons of a card beside the card, so pressing one doesn't open it", () => {
    const onClick = vi.fn();
    const send = vi.fn();
    render(
      <Board
        columns={[{ id: "w", title: "W", empty: "", total: 2, cards: [card("x"), card("y")] }]}
        asOf={1}
        opens={() => ({ onClick })}
        ways={(c) =>
          c.key === "x" ? (
            <button type="button" onClick={send}>
              Send
            </button>
          ) : null
        }
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(send).toHaveBeenCalled();
    expect(onClick).not.toHaveBeenCalled();
  });
});

describe("what is on their desks", () => {
  it("shows the real words, and nothing when there are none", () => {
    const { container, rerender } = render(<Screens items={[]} onOpen={() => null} />);
    expect(container.innerHTML).toBe("");
    rerender(
      <Screens
        items={[
          {
            ...{ key: "1", agent: "ops.support", agent_title: "Help desk", title: "One bag only?", state: "Answered" },
            ...{ at: ago(3), live: false, decision_id: null, ref: null },
            shape: "chat",
            messages: [
              { from: "them", text: "Can it be ground?" },
              { from: "us", text: "Yes, we grind it fine." },
            ],
          },
        ]}
        onOpen={() => null}
      />,
    );
    expect(screen.getByText("Yes, we grind it fine.")).toBeTruthy();
    expect(screen.getByText("Answered, 3 minutes ago")).toBeTruthy();
  });
});

describe("one yes for many", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("lists every card first and leaves out what was unticked", async () => {
    const fetch = vi.fn(
      async (_url: RequestInfo | URL, _init?: RequestInit) =>
        new Response("{}", { headers: { "content-type": "application/json" } }),
    );
    vi.stubGlobal("fetch", fetch);
    const cards = ["a", "b", "c"].map((k) => card(k, { can_yes: true, decision_id: k }));
    render(wrap(<YesToAll bid="b1" cards={cards} waiting={5} />));
    fireEvent.click(screen.getByRole("button", { name: "Say yes to 3" }));
    expect(screen.getAllByRole("checkbox")).toHaveLength(3);
    fireEvent.click(screen.getByRole("checkbox", { name: /Card b/ }));
    fireEvent.click(screen.getByRole("button", { name: "Yes to 2" }));
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
    expect(fetch.mock.calls.map(([url]) => String(url).split("/decisions/")[1])).toEqual(["a/approve", "c/approve"]);
  });
});
