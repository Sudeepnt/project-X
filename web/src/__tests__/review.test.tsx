import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { type ReactNode, useState } from "react";
import { Toaster } from "sonner";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CardHere, SendAll, ThreeWays, WaitsHere } from "@/components/review";
import type { Decision } from "@/lib/types";

const NONE_INCLUDED = { a_month: 0, used: 0, left: 0, next_on: "2027-01-01" };
const card = (over: Partial<Decision> = {}, choices: Partial<NonNullable<Decision["choices"]>> = {}) =>
  ({
    id: "d1",
    kind: "approval",
    title: "Publish a post",
    status: "pending",
    plain: true,
    choices: {
      may_send: true,
      may_always: true,
      price_minor: 25,
      currency: "USD",
      included: NONE_INCLUDED,
      enough_for: 40,
      can_top_up: false,
      scope: "gtm.content",
      kind: "Content publishing",
      waiting_like_it: 3,
      waiting_in_all: 9,
      rule: "me",
      ...choices,
    },
    ...over,
  }) as unknown as Decision;

const TERMS = {
  price_minor: 25,
  currency: "USD",
  included: NONE_INCLUDED,
  enough_for: 40,
  can_top_up: true,
  topup_options_minor: [1000, 2000],
  may_send: true,
  may_always: true,
  waiting: 9,
  everything: "founder",
};

// There is no router around a card on its own: a link is a plain one here.
vi.mock("@/lib/nav", () => ({
  Link: ({ to, children, ...rest }: { to: string; children: ReactNode }) => (
    <a href={to} {...rest}>
      {children}
    </a>
  ),
}));

type Answer = { status?: number; body: unknown };
/** A server that answers by path, and remembers what it was sent. */
function server(answers: Record<string, Answer> = {}) {
  const known: Record<string, Answer> = {
    "/decisions/terms": { body: TERMS },
    "/api/v1/auth/me": { body: { user: { id: "u1" }, businesses: [{ id: "b1", role: "owner" }] } },
    ...answers,
  };
  const asked: { url: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input).replace("/api/v1/b/b1", "");
      if (init?.method && init.method !== "GET")
        asked.push({ url, body: init.body ? JSON.parse(String(init.body)) : null });
      const a = known[url] ?? { body: {} };
      return new Response(JSON.stringify(a.body), {
        status: a.status ?? 200,
        headers: { "content-type": "application/json" },
      });
    }),
  );
  return asked;
}
const show = (children: ReactNode) =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      {children}
      <Toaster />
    </QueryClientProvider>,
  );
/** Two that wait; the first leaves the list once it is sent. */
function Two() {
  const [sent, setSent] = useState(false);
  return (
    <>
      {sent ? null : <ThreeWays bid="b1" d={card()} onReview={() => {}} onSent={() => setSent(true)} />}
      <ThreeWays bid="b1" d={card({ id: "d2", title: "Send a quote" })} onReview={() => {}} />
    </>
  );
}
const WENT = { sent: 1, left: 0, scope: null, kind: null, undo: { ids: ["d1"], scope: null, before: [] } };

describe("the three choices on a waiting card", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("shows them on the card, one press each, and nothing to tick first", () => {
    server();
    const review = vi.fn();
    show(<ThreeWays bid="b1" d={card()} onReview={review} />);
    const row = within(screen.getByRole("group", { name: "Who reviews: Publish a post" }));
    expect(row.getAllByRole("button")).toHaveLength(3);
    expect(screen.queryByRole("radio")).toBeNull();
    fireEvent.click(row.getByRole("button", { name: "Review" }));
    expect(review).toHaveBeenCalled();
  });

  it("sends this one with one press, and takes it back with one more", async () => {
    const asked = server({ "/decisions/d1/review": { body: WENT } });
    show(<ThreeWays bid="b1" d={card()} onReview={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Send to the Project X team: Publish a post" }));
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() => expect(asked).toHaveLength(2));
    expect(asked[0]).toEqual({ url: "/decisions/d1/review", body: { to: "projectx" } });
    expect(asked[1]).toEqual({ url: "/decisions/take-back", body: WENT.undo });
  });

  it("keeps the place of someone who works with the keyboard: on to the next card", async () => {
    server({ "/decisions/d1/review": { body: WENT } });
    show(<Two />);
    const send = screen.getByRole("button", { name: "Send to the Project X team: Publish a post" });
    send.focus();
    fireEvent.click(send, { detail: 0 });
    const then = within(screen.getByRole("group", { name: "Who reviews: Send a quote" }));
    await waitFor(() => expect(then.getByRole("button", { name: "Review" })).toHaveFocus());
  });

  it("always sends this kind with one press, the ones that wait too", async () => {
    const went = { ...WENT, sent: 4, scope: "gtm.content", kind: "Content publishing" };
    const asked = server({ "/decisions/d1/review": { body: went } });
    show(<ThreeWays bid="b1" d={card()} onReview={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Always send “Content publishing” to the Project X team" }));
    expect(
      await screen.findByText(/“Content publishing” always goes to the Project X team now. 4 went over./),
    ).toBeVisible();
    expect(asked[0]?.body).toEqual({ to: "projectx", always: true, waiting_too: true });
  });

  it("opens the way to add money when the balance is empty, and sends it once that is in", async () => {
    const asked = server({
      "/decisions/d1/review": { status: 409, body: { code: "wallet_empty", detail: "There isn't enough" } },
    });
    show(<ThreeWays bid="b1" d={card()} onReview={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Send to the Project X team: Publish a post" }));
    expect(await screen.findByRole("dialog", { name: "Your help balance is empty" })).toBeVisible();
    fireEvent.click(await screen.findByRole("button", { name: /Add \$10/ }));
    await waitFor(() => expect(asked).toHaveLength(2));
    expect(asked[1]).toEqual({ url: "/decisions/d1/review", body: { to: "projectx", when_paid: true } });
  });

  it("leaves out what this person may not do", () => {
    server();
    const { rerender } = show(<ThreeWays bid="b1" d={card({}, { may_always: false })} onReview={() => {}} />);
    expect(screen.getAllByRole("button")).toHaveLength(2);
    rerender(
      <QueryClientProvider client={new QueryClient()}>
        <ThreeWays bid="b1" d={card({}, { may_send: false, may_always: false })} />
      </QueryClientProvider>,
    );
    expect(screen.queryByRole("group")).toBeNull();
  });

  it("says who has it, with the way back, once it is with our people", () => {
    server();
    show(<CardHere bid="b1" d={card({ review: { with: "projectx" } as Decision["review"] })} />);
    expect(screen.getByText("With the Project X team")).toBeVisible();
    expect(screen.getByRole("button", { name: "Take it back: Publish a post" })).toBeVisible();
    expect(screen.queryByRole("group")).toBeNull();
  });
});

describe("a card shown on the page of the thing it is about", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("has its yes and the two ways to hand it over", async () => {
    server({ "/decisions/d1": { body: card() } });
    show(
      <WaitsHere bid="b1" id="d1">
        Nothing has been sent.
      </WaitsHere>,
    );
    expect(await screen.findByRole("group", { name: "Who reviews: Publish a post" })).toBeVisible();
    expect(screen.getByText("Waiting for your yes.")).toBeVisible();
    expect(screen.getByRole("link", { name: "Open the card" })).toHaveAttribute("href", "/b/b1/decisions/d1");
  });

  it("asks the server once for a page with many of them", async () => {
    server({
      "/decisions?ids=d1,d2": { body: { items: [card(), card({ id: "d2", title: "Pay a bill" })] } },
    });
    show(
      <>
        <CardHere bid="b1" id="d1" />
        <CardHere bid="b1" id="d2" />
      </>,
    );
    expect(await screen.findByRole("group", { name: "Who reviews: Pay a bill" })).toBeVisible();
    const cards = vi.mocked(fetch).mock.calls.filter(([url]) => /decisions(\/d|\?)/.test(String(url)));
    expect(cards).toHaveLength(1);
  });
});

describe("everything that waits", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("goes over in one press, with the price beside it", async () => {
    const asked = server({ "/decisions/send": { body: { ...WENT, sent: 9 } } });
    show(<SendAll bid="b1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Send all 9" }));
    expect(screen.getByText(/\$0.25 each, only when it's done/)).toBeVisible();
    expect(await screen.findByText(/9 went to the Project X team/)).toBeVisible();
    expect(asked[0]).toEqual({ url: "/decisions/send", body: { always: false } });
  });

  it("says how many checks the plan still has before it says a price", async () => {
    const plan = { a_month: 20, used: 15, left: 5, next_on: "2027-01-01" };
    server({ "/decisions/terms": { body: { ...TERMS, included: plan, enough_for: 7 } } });
    show(<SendAll bid="b1" />);
    expect(
      await screen.findByText(
        /Included in your plan: 5 of 20 checks left this month, then \$0.25 each. You have enough for 7./,
      ),
    ).toBeVisible();
  });

  it("offers to send it when the plan's new checks come, once this month's are used", async () => {
    const plan = { a_month: 20, used: 20, left: 0, next_on: "2027-01-01" };
    const asked = server({
      "/decisions/terms": { body: { ...TERMS, included: plan, enough_for: 0, can_top_up: false } },
      "/decisions/d1/review": { status: 409, body: { code: "wallet_empty", detail: "Used" } },
    });
    show(<ThreeWays bid="b1" d={card({}, { included: plan, enough_for: 0 })} onReview={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Send to the Project X team: Publish a post" }));
    expect(await screen.findByText("This month's 20 checks are used")).toBeVisible();
    fireEvent.click(await screen.findByRole("button", { name: "Send it on January 1" }));
    await waitFor(() => expect(asked).toHaveLength(2));
    expect(asked[1]?.body).toEqual({ to: "projectx", when_paid: true });
  });
});
