import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { clientPlace, deskPlace } from "./data";
import { Knows } from "./Knows";
import { WorldAtDesk, WorldOutside } from "./World";
import { answerWord, freshWord, inWords, newsWord } from "./words";

vi.mock("@/lib/nav", () => ({
  Link: ({ to, children, className }: { to: string; children: ReactNode; className?: string }) => (
    <a href={to} className={className}>
      {children}
    </a>
  ),
  useNavigate: () => () => {},
}));

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const wrap = (node: ReactNode) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    {node}
  </QueryClientProvider>
);

const RIVAL = { rival: { work: "data_lists", takes_pct: 25, cut_pct: 0 } };
const ITEM = {
  id: "w1",
  kind: "release",
  work_name: "Data and lead lists",
  title: "Leadloom, an AI agent that builds lead lists",
  says: "Type who you want to reach.",
  url: "https://leadloom.example/",
  source: "Hacker News",
  published_on: "2026-12-26",
  found_on: "2026-12-28",
  price_text: "$49 a month",
  checked: false,
  note: "",
  state: "told",
  answer: "",
  means: "It does data and lead lists. That is about 7 in 10 of the money you won in the last year.",
  do: "Charge ₹23,000 instead of ₹25,000 for “Monthly lead list” on new offers.",
  effect: {
    currency: "INR",
    share: 0.73,
    won_minor: 116_000_000,
    won_deals: 32,
    shows: "too_early",
    take: 0.25,
    measured: false,
    cut: 0.07,
    choices: [
      { takes: 0.1, loses_minor: 11_600_000, cut: 0.03, loses_with_cut_minor: 9_000_000 },
      { takes: 0.25, loses_minor: 29_000_000, cut: 0.07, loses_with_cut_minor: 21_750_000 },
      { takes: 0.5, loses_minor: 58_000_000, cut: 0.15, loses_with_cut_minor: 40_000_000 },
    ],
    lines: [
      {
        name: "Monthly lead list",
        now_minor: 2_500_000,
        suggested_minor: 2_300_000,
        lowest_minor: 2_150_000,
        on_list: true,
      },
    ],
    what: RIVAL,
    what_with_cut: RIVAL,
  },
};
const WORLD = {
  currency: "INR",
  items: [ITEM],
  watch: [
    {
      id: "p1",
      kind: "work",
      value: "data_lists",
      label: "Data and lead lists",
      origin: "auto",
      prices: [],
      problem: "",
    },
    {
      id: "p2",
      kind: "page",
      value: "https://rival.example/pricing",
      label: "rival.example/pricing",
      origin: "person",
      prices: ["$20 a month"],
      read_on: "2026-12-28",
      problem: "",
    },
  ],
  looked_at: null,
  sources: ["Hacker News", "GitHub"],
  inflation: { per_year: 0.05, as_of: "2025", source: "World Bank", url: "https://data.worldbank.org/" },
  rates: [],
  kinds_of_work: [
    { key: "data_lists", name: "Data and lead lists" },
    { key: "translation", name: "Translation" },
  ],
  departments: [
    {
      area: "sales",
      title: "Marketing and sales",
      state: "current",
      latest: "2026-12-27",
      facts: [
        {
          what: "Deals",
          use: "counted",
          how: "How often you win",
          count: 64,
          latest: "2026-12-27",
          state: "current",
          add: "",
        },
      ],
      feeds: [],
    },
    {
      area: "money",
      title: "Money and books",
      state: "none",
      latest: null,
      facts: [
        {
          what: "Bills to pay",
          use: "counted",
          how: "When money leaves",
          count: 0,
          latest: null,
          state: "none",
          add: "Add the bills you have to pay",
        },
      ],
      feeds: [],
    },
  ],
};

/** A server that answers reads with `WORLD` and remembers what was sent. */
function server(world: unknown = WORLD, sent: Record<string, unknown> = {}) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method && init.method !== "GET") {
        sent[`${init.method} ${url}`] = init.body ? JSON.parse(String(init.body)) : null;
        return json({ decision_id: null, test_id: "t1" }, 202);
      }
      return url.endsWith("/knows") ? json({ departments: WORLD.departments }) : json(world);
    }),
  );
  return sent;
}
afterEach(() => vi.unstubAllGlobals());

describe("the world outside, for the business", () => {
  it("says what came out, what it means, what to charge, and that nobody checked it yet", async () => {
    server();
    render(wrap(<WorldOutside place={clientPlace("b1")} />));
    expect(await screen.findByText(/That is about 7 in 10 of the money you won/)).toBeInTheDocument();
    expect(screen.getByText(/Charge ₹23,000 instead of ₹25,000/)).toBeInTheDocument();
    expect(screen.getByText("Not checked by a person yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Leadloom/ })).toHaveAttribute("rel", "noopener noreferrer nofollow");
  });

  it("changes both figures with the share the reader believes in, and sends exactly that to the simulation", async () => {
    server();
    const tried = vi.fn();
    render(wrap(<WorldOutside place={clientPlace("b1")} onTry={tried} />));
    expect(await screen.findByText(/290,000 less a year/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "half" }));
    expect(screen.getByText(/580,000 less a year/)).toBeInTheDocument();
    expect(screen.getByText("If you charge 15% less")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /and we charge 15% less/ }));
    // half would go, and the lower price keeps half of those: a quarter goes
    expect(tried).toHaveBeenCalledWith({
      text: "A new tool takes half of our data and lead lists customers, and we charge 15% less",
      what: { rival: { work: "data_lists", takes_pct: 25, cut_pct: 15 } },
    });
  });

  it("lowers a price as a test first, from the price we suggest, and warns below the lowest that pays", async () => {
    const sent = server();
    render(wrap(<WorldOutside place={clientPlace("b1")} />));
    fireEvent.click(await screen.findByRole("button", { name: "Lower the price" }));
    const sheet = within(await screen.findByRole("dialog"));
    const price = sheet.getByLabelText(/New price/);
    expect(price).toHaveValue("23000");
    fireEvent.change(price, { target: { value: "20000" } });
    expect(sheet.getByText(/you would earn less than by leaving the price/)).toBeInTheDocument();
    fireEvent.change(price, { target: { value: "22500" } });
    fireEvent.click(sheet.getByRole("button", { name: "Start the test" }));
    await waitFor(() =>
      expect(sent["POST /api/v1/b/b1/strategy/world/w1/price"]).toEqual({
        line: "Monthly lead list",
        new_minor: 2_250_000,
        test: true,
      }),
    );
  });

  it("takes an answer, and lets a watched kind of work go", async () => {
    const sent = server();
    render(wrap(<WorldOutside place={clientPlace("b1")} />));
    fireEvent.click(await screen.findByRole("button", { name: "Not about us" }));
    await waitFor(() => expect(sent["POST /api/v1/b/b1/strategy/world/w1/answer"]).toEqual({ answer: "not_us" }));
    expect(screen.getByText(/Prices on it: \$20 a month/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Stop watching Data and lead lists" }));
    await waitFor(() => expect(sent).toHaveProperty(["DELETE /api/v1/b/b1/strategy/world/watch/p1"]));
  });

  it("says so when nothing is new, and shows no figures it doesn't have", async () => {
    server({ ...WORLD, items: [] });
    const { unmount } = render(wrap(<WorldOutside place={clientPlace("b1")} />));
    expect(await screen.findByText("Nothing new outside about what you sell")).toBeInTheDocument();
    unmount();
    const bare = { ...ITEM, do: "", effect: { ...ITEM.effect, share: null, choices: [], lines: [], what: null } };
    server({ ...WORLD, items: [bare] });
    render(wrap(<WorldOutside place={clientPlace("b1")} />));
    expect(await screen.findByText(/It does data and lead lists/)).toBeInTheDocument();
    expect(screen.queryByText(/less a year/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Lower the price" })).toBeNull();
  });
});

describe("the same, at our desk", () => {
  it("is read only: nobody on our team answers or changes a price for the client from here", async () => {
    server();
    render(wrap(<WorldAtDesk place={deskPlace("b1")} />));
    expect(await screen.findByText(/That is about 7 in 10/)).toBeInTheDocument();
    for (const name of ["Lower the price", "Not about us", "Keep an eye on it", "Add"])
      expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.queryByRole("button", { name: /Stop watching/ })).toBeNull();
  });
});

describe("what the simulation knows", () => {
  it("names every department, how fresh it is, what to add, and where a public figure comes from", async () => {
    server();
    render(wrap(<Knows place={clientPlace("b1")} />));
    expect(await screen.findByText(/1 of 2 departments have records that are up to date/)).toBeInTheDocument();
    expect(screen.getByText("Deals: 64")).toBeInTheDocument();
    expect(screen.getByText("Up to date")).toBeInTheDocument();
    expect(screen.getByText(/To make it surer: add the bills you have to pay/)).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "World Bank, 2025" })).toBeInTheDocument();
  });
});

describe("words", () => {
  it("says shares the way people do, and survives a key it doesn't know", () => {
    expect([0.1, 0.25, 0.5, 0.33].map(inWords)).toEqual(["1 in 10", "1 in 4", "half", "33%"]);
    expect(newsWord("new_thing").label).toBe("New thing");
    expect(freshWord("half_read").label).toBe("Half read");
    expect(answerWord("someday")).toBe("Someday");
  });
});
