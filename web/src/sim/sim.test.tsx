import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { askAndWait, SimAsk, SimOpinions } from "@/sim";
import { AnswerBody } from "@/sim/Answer";

// The two pieces only need links to render as links: no router is set up here.
vi.mock("@/lib/nav", () => ({
  Link: ({ to, children, className }: { to: string; children: ReactNode; className?: string }) => (
    <a href={to} className={className}>
      {children}
    </a>
  ),
}));

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const wrap = (node: ReactNode) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    {node}
  </QueryClientProvider>
);
const OPINIONS = {
  label: "Estimates worked out from your own records, each with its chance. Not professional advice.",
  opinions: [
    {
      id: "o1",
      key: "goal",
      level: "good",
      say: "As things are, there is about a 7 in 10 chance of reaching your goal “130 new subscribers” in time.",
      reason: "Over the next 2 months, new contacts most likely come to about 192.",
      trust: "medium",
      outcome: "open",
      check_on: "2027-02-22",
      action: { label: "Open your goal", area: "goals", record: { kind: "goal", id: "g1" } },
    },
    {
      id: "o2",
      key: "campaign",
      say: "Stopping “Office tastings” would free about INR 15,634 a month.",
      trust: "someday_new",
      outcome: "none",
      action: { label: "See it as a what-if", area: "what-if", ask: "Stop Office tastings", what: { campaign: {} } },
    },
  ],
};

afterEach(() => vi.unstubAllGlobals());

describe("the two pieces the cockpit uses", () => {
  it("SimOpinions shows nothing at all when there are no opinions", async () => {
    const fetched = vi.fn(async (_url: string) => json({ opinions: [] }));
    vi.stubGlobal("fetch", fetched);
    const { container } = render(wrap(<SimOpinions bid="b1" />));
    await waitFor(() => expect(fetched).toHaveBeenCalled());
    expect(String(fetched.mock.calls[0]?.[0])).toBe("/api/v1/b/b1/strategy/engine/opinions");
    expect(container).toBeEmptyDOMElement();
  });

  it("SimOpinions shows each opinion with its trust and one thing to do, and survives a word it does not know", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json(OPINIONS)),
    );
    render(wrap(<SimOpinions bid="b1" />));
    expect(await screen.findByText(/about a 7 in 10 chance/)).toBeInTheDocument();
    expect(screen.getByText(/Not professional advice/)).toBeInTheDocument();
    expect(screen.getByText("A fair guide")).toBeInTheDocument();
    expect(screen.getByText("Someday new")).toBeInTheDocument(); // an unknown trust word, shown as plain words
    expect(screen.getByRole("link", { name: "Open your goal" })).toHaveAttribute("href", "/b/b1/goals/g1");
    // a what-if is tried on the What if page, which runs it once
    expect(screen.getByRole("link", { name: "See it as a what-if" })).toHaveAttribute("href", "/b/b1/what-if?try=o2");
  });

  it("SimAsk stores the question, then reads it until the answer is there", async () => {
    const asked = { id: "q1", text: "What if we get 30% more leads?", status: "queued", asked_by: { you: true } };
    const done = {
      ...asked,
      status: "answered",
      understood: "What I ran: 30% more new leads, over 2 months.",
      answer: { headline: "New contacts most likely come to about 258.", trust: "medium", currency: "INR" },
    };
    const fetched = vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST") return json(asked, 202);
      if (url.endsWith("/questions/q1")) return json(done);
      return json({ items: [] });
    });
    vi.stubGlobal("fetch", fetched);
    render(wrap(<SimAsk bid="b1" />));
    fireEvent.change(screen.getByLabelText("Ask a what-if"), { target: { value: asked.text } });
    fireEvent.click(screen.getByRole("button", { name: "Ask the simulation" }));
    expect(await screen.findByText("New contacts most likely come to about 258.")).toBeInTheDocument();
    expect(screen.getByText(/What I ran: 30% more new leads/)).toBeInTheDocument();
    const post = fetched.mock.calls.find((c) => c[1]?.method === "POST");
    expect(post?.[0]).toBe("/api/v1/b/b1/strategy/engine/questions");
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({ text: asked.text, surface: "cockpit" });
  });

  it("askAndWait gives one promise for both steps", async () => {
    let reads = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_url: string, init?: RequestInit) => {
        if (init?.method === "POST") return json({ id: "q2", text: "x", status: "queued" }, 202);
        reads += 1;
        return json({
          id: "q2",
          text: "x",
          status: reads < 2 ? "running" : "cannot",
          reply: "Not yet.",
          missing: ["Costs"],
        });
      }),
    );
    const q = await askAndWait("b1", "What if rent goes up by 20,000 a month?");
    expect(q.status).toBe("cannot");
    expect(q.missing).toEqual(["Costs"]);
    expect(reads).toBe(2);
  });
});

describe("a question the records say nothing about", () => {
  it("asks what you think it would do, and asks again with that guess", () => {
    const onAsk = vi.fn();
    const q = { id: "q1", text: "What if we paint the shop blue?", status: "cannot", reply: "I can't simulate that." };
    render(wrap(<AnswerBody q={q as never} onAsk={onAsk} />));
    fireEvent.click(screen.getByRole("button", { name: /^Many more leads/ }));
    expect(onAsk).toHaveBeenCalledWith("What if we paint the shop blue, if it brings 50% more leads?");
  });
});
