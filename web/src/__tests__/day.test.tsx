import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FirstCard, wordsOf } from "@/cockpit/First";
import type { Day, DayBlock } from "@/components/floor/data";
import { DayLine, hours, place } from "@/components/floor/day";
import type { Decision } from "@/lib/types";

const MIDNIGHT = Date.UTC(2026, 4, 4);
const at = (hour: number) => new Date(MIDNIGHT + hour * 3_600_000).toISOString();
const ms = (hour: number) => MIDNIGHT + hour * 3_600_000;
const block = (start: number, end: number, more: Partial<DayBlock> = {}): DayBlock => ({
  key: `${start}`,
  state: "done",
  start: at(start),
  end: at(end),
  title: "Answered a customer",
  note: "Help desk",
  n: 1,
  agents: [{ key: "ops.support", title: "Help desk" }],
  items: [
    {
      at: at(start),
      title: "Answered a customer",
      note: "",
      agent: "ops.support",
      agent_title: "Help desk",
      decision_id: "d1",
      ref: null,
    },
  ],
  ...more,
});
const day = (blocks: DayBlock[], now = 13): Day => ({
  at: at(now),
  day: "2026-05-04",
  timezone: "UTC",
  from: at(0),
  until: at(24),
  lanes: [{ key: "ops", name: "Work and support", kind: "department", blocks }],
});

describe("where the blocks of a day go", () => {
  it("shows a working day, and more where something lies outside it", () => {
    expect(hours(day([])).map((x) => (x - MIDNIGHT) / 3_600_000)).toEqual([8, 19]);
    expect(hours(day([block(5.5, 6), block(20, 21)])).map((x) => (x - MIDNIGHT) / 3_600_000)).toEqual([5, 22]);
    expect(hours(day([], 23.5)).map((x) => (x - MIDNIGHT) / 3_600_000)).toEqual([8, 24]);
  });

  it("never lays one block, or its words, on another", () => {
    const placed = place([block(9, 9), block(9.1, 9.2), block(9.3, 12), block(9.4, 9.5)], ms(8), ms(18), 1000, ms(13));
    for (const a of placed)
      for (const b of placed)
        if (a !== b && a.row === b.row) expect(a.left + a.width <= b.left || b.left + b.width <= a.left).toBe(true);
    expect(placed.find((p) => p.width > 200)?.words).toBe("inside");
  });

  it("keeps what is over behind the present, and what is planned ahead of it", () => {
    const [over, ahead] = place(
      [block(12.99, 13), block(13.01, 13.01, { state: "planned" })],
      ms(8),
      ms(18),
      1000,
      ms(13),
    );
    expect((over?.left ?? 999) + (over?.width ?? 0)).toBeLessThanOrEqual(500);
    expect(ahead?.left).toBeGreaterThan(500);
  });
});

describe("the day by the hour", () => {
  it("says what a block is without its colour, and opens what is in it", async () => {
    const open = vi.fn();
    render(
      <DayLine
        day={day([block(9, 9.2, { state: "asked", n: 9 })])}
        to={() => null}
        opens={(i) => (i.decision_id ? () => open(i.decision_id) : null)}
      />,
    );
    const lane = screen.getByText("Work and support").closest("li") as HTMLElement;
    expect(within(lane).getByText("9 asked for a yes")).toBeInTheDocument();
    fireEvent.click(
      within(lane).getByRole("button", { name: /Answered a customer, Help desk\. Asked for a yes, 9:00/ }),
    );
    expect(await screen.findByText("And 8 more")).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: /^Answered a customer9:00/ }));
    expect(open).toHaveBeenCalledWith("d1");
  });

  it("says so when nothing happened yet", () => {
    render(<DayLine day={day([])} to={() => null} opens={() => null} />);
    expect(screen.getByText("Nothing yet today")).toBeInTheDocument();
  });
});

const card = (more: Partial<Decision> = {}) =>
  ({
    id: "d1",
    action_type: "ops.reply_ticket",
    kind: "approval",
    status: "pending",
    title: "Answer “Can I move my dates?”",
    summary: "Can I move my dates?",
    why_now: null,
    payload: { text: "Yes, any day before Wednesday." },
    preview: { incoming: "Can I move my dates?" },
    created_at: new Date().toISOString(),
    yes: "Approve and send",
    plain: true,
    ...more,
  }) as unknown as Decision;
const show = (d: Decision, onOpen = () => {}) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <FirstCard bid="b1" d={d} onOpen={onOpen} />
    </QueryClientProvider>,
  );

describe("the first card on Home", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("shows the words that would go out once, and its yes says what it does", async () => {
    const fetch = vi.fn(
      async (_url: RequestInfo | URL, _init?: RequestInit) =>
        new Response(JSON.stringify({ businesses: [] }), { headers: { "content-type": "application/json" } }),
    );
    vi.stubGlobal("fetch", fetch);
    show(card());
    expect(screen.getByText("Yes, any day before Wednesday.")).toBeInTheDocument();
    expect(screen.getAllByText(/^“?Can I move my dates\?”?$/)).toHaveLength(1);
    // The card has only just come up under the finger: a press that quick belongs to the one before it.
    fireEvent.click(screen.getByRole("button", { name: "Approve and send" }));
    await new Promise((r) => setTimeout(r, 450));
    expect(fetch.mock.calls.some(([url]) => String(url).endsWith("/approve"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Approve and send" }));
    await waitFor(() =>
      expect(fetch.mock.calls.map(([url]) => String(url))).toContain("/api/v1/b/b1/decisions/d1/approve"),
    );
  });

  it("asks to open a card a yes alone does not answer", () => {
    const open = vi.fn();
    show(card({ plain: false, yes: "Approve this payment", cost_minor: 5000, currency: "INR" }), open);
    expect(screen.queryByRole("button", { name: /Approve/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Review" }));
    expect(open).toHaveBeenCalled();
  });

  it("finds the words wherever the work keeps them", () => {
    expect(wordsOf(card({ preview: { variants: [{ platform: "linkedin", text: " Hello " }] } }))).toEqual({
      asked: "",
      words: "Hello",
      where: "LinkedIn",
    });
    expect(wordsOf(card({ preview: null, payload: {} })).words).toBe("");
  });
});
