import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, waitFor } from "@testing-library/react";
import { Wallet } from "lucide-react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { readable } from "@/cockpit/AskBox";
import { answerFromTurn, isWhatIf } from "@/cockpit/ask";
import { target } from "@/cockpit/go";
import { Opinions, opinionsFrom } from "@/cockpit/Opinions";
import { MAX_PINS, togglePin } from "@/cockpit/pins";
import {
  areasOfDepartment,
  findPlaces,
  knownFirstParts,
  matchScore,
  placesIn,
  resolveLink,
  tabInAddress,
  visibleAreas,
} from "@/cockpit/places";
import { LEGACY } from "@/hubs/legacy";
import { AREAS, areaPath, GROUPS, recordPath } from "@/hubs/registry";
import type { HubMeta } from "@/hubs/types";

const hub = (over: Partial<HubMeta> & { id: string; title: string }): HubMeta => ({
  blurb: "",
  icon: Wallet,
  group: "money",
  tabs: [],
  ...over,
});
const money = hub({
  id: "money",
  title: "Money",
  area: "finance",
  tabs: [
    { id: "invoices", label: "Invoices", keywords: ["bill a customer"] },
    { id: "quotes", label: "Quotes" },
  ],
  keywords: ["payment"],
  opens: ["invoice"],
});
const books = hub({
  id: "books",
  title: "Books",
  area: "finance",
  tabs: [
    { id: "overview", label: "Overview" },
    { id: "reports", label: "Reports", keywords: ["forecast", "profit"] },
  ],
});
const people = hub({
  id: "people",
  title: "People",
  group: "team",
  area: "people",
  minRole: "editor",
  tabs: [{ id: "hiring", label: "Hiring" }],
});
const WITH_HUBS = [money, books, people, ...LEGACY];

describe("the list of areas", () => {
  it("describes every older page once, in a group that exists", () => {
    const ids = LEGACY.map((l) => l.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const l of LEGACY) {
      expect(GROUPS.some((g) => g.id === l.group)).toBe(true);
      expect(l.title && l.blurb).toBeTruthy();
    }
    // The pages the product had before hubs: none may go missing from the launcher.
    for (const id of [
      "goals",
      "campaigns",
      "content",
      "channels",
      "ads",
      "audience",
      "inbox",
      "email",
      "pages",
      "analytics",
      "village",
      "tools",
      "help",
      "what-if",
      "brand",
      "settings",
      "decisions",
    ])
      expect(AREAS.some((a) => a.id === id)).toBe(true);
  });

  it("builds the address of an area and of a tab, also where an older page names its tab differently", () => {
    expect(areaPath("b1", "audience")).toBe("/b/b1/audience");
    expect(areaPath("b1", "audience", "deals")).toBe("/b/b1/audience?tab=deals");
    expect(areaPath("b1", "content", "needs_review")).toBe("/b/b1/content?view=needs_review");
    expect(target("/b/b1/audience?tab=deals")).toEqual({ to: "/b/b1/audience", search: { tab: "deals" } });
    expect(target("/b/b1/today")).toEqual({ to: "/b/b1/today" });
  });

  it("finds the screen of a goal and of a decision among the older pages", () => {
    expect(recordPath("b1", "decision", "d1")).toBe("/b/b1/decisions/d1");
    expect(recordPath("b1", "goal", "g1")).toBe("/b/b1/goals/g1");
    expect(recordPath("b1", "no-such-kind", "x")).toBeNull();
  });
});

describe("finding a place by its plain name", () => {
  it("finds an area, a tab, and either by another word", () => {
    expect(findPlaces("village", WITH_HUBS)[0]?.label).toBe("Village");
    expect(findPlaces("invoices", WITH_HUBS)[0]?.label).toBe("Money · Invoices");
    expect(findPlaces("invoice", WITH_HUBS)[0]?.label).toBe("Money · Invoices");
    expect(findPlaces("posting queue", WITH_HUBS)[0]?.label).toBe("Channels · Posting queue");
    expect(findPlaces("newsletter", WITH_HUBS).map((p) => p.label)).toContain("Email");
    expect(findPlaces("money quo", WITH_HUBS)[0]?.label).toBe("Money · Quotes");
    expect(findPlaces("zzzz", WITH_HUBS)).toEqual([]);
    expect(findPlaces("  ", WITH_HUBS)).toEqual([]);
  });

  it("scores for the search list: every word must match, the name counts most", () => {
    expect(matchScore("Money · Invoices", "inv")).toBeGreaterThan(0);
    expect(matchScore("Money · Invoices", "inv hiring")).toBe(0);
    expect(matchScore("Email", "newsletter", ["newsletter"])).toBeGreaterThan(0);
    expect(matchScore("Money", "money")).toBeGreaterThan(matchScore("Books", "money", ["money"]));
    expect(matchScore("Anything", "")).toBe(1);
  });

  it("names the places a whole sentence talks about", () => {
    expect(placesIn("who has not paid their invoices", WITH_HUBS)[0]?.label).toBe("Money · Invoices");
    expect(placesIn("remind me to check the deals", WITH_HUBS).map((p) => p.label)).toContain("Audience · Deals");
    expect(placesIn("what is the weather", WITH_HUBS)).toEqual([]);
  });
});

describe("who sees what", () => {
  it("hides what a role may not see, and other departments from a narrow membership", () => {
    expect(visibleAreas({ role: "viewer" }, WITH_HUBS)).not.toContain(people);
    expect(visibleAreas({ role: "editor" }, WITH_HUBS)).toContain(people);
    const narrow = visibleAreas({ role: "editor", areas: ["finance"] }, [...WITH_HUBS, ...LEGACY]);
    expect(narrow).toContain(money);
    expect(narrow).not.toContain(people);
    // What belongs to no department is for the whole business; the waiting list stays (the server filters it).
    expect(narrow.some((a) => a.id === "settings")).toBe(false);
    expect(narrow.some((a) => a.id === "decisions")).toBe(true);
    expect(visibleAreas({ role: "owner", areas: [] }, WITH_HUBS)).toHaveLength(WITH_HUBS.length);
    expect(visibleAreas(undefined, WITH_HUBS)).toHaveLength(WITH_HUBS.length);
  });
});

describe("a department and its areas", () => {
  it("opens the hubs that claimed the department, else the older page that shows it", () => {
    expect(areasOfDepartment("finance", WITH_HUBS).map((a) => a.id)).toEqual(["money", "books"]);
    expect(areasOfDepartment("gtm", LEGACY).map((a) => a.id)).toEqual(["goals"]);
    expect(areasOfDepartment("network", LEGACY).map((a) => a.id)).toEqual(["village"]);
    expect(areasOfDepartment("a-department-from-2031", LEGACY)).toEqual([]);
  });
});

describe("old and server-side addresses", () => {
  it("sends the server's own addresses to the screen that shows the thing", () => {
    expect(resolveLink("finance/forecast", {}, WITH_HUBS)).toBe("/books?tab=reports");
    expect(resolveLink("finance/anything", {}, WITH_HUBS)).toBe("/money");
    expect(resolveLink("gtm/pipeline", {}, LEGACY)).toBe("/audience?tab=deals");
    expect(resolveLink("gtm/crisis", {}, LEGACY)).toBe("/channels?tab=queue");
    expect(resolveLink("settings/integrations", { ok: "1" }, LEGACY)).toBe("/tools?ok=1");
    expect(resolveLink("reminders/abc", {}, LEGACY)).toBe("/today");
    expect(resolveLink("people/hiring", {}, WITH_HUBS)).toBe("/people?tab=hiring");
  });

  it("says so when nothing fits, and never answers with an address that has no screen", () => {
    expect(resolveLink("no-such-place/at-all", {}, WITH_HUBS)).toBeNull();
    expect(resolveLink("", {}, WITH_HUBS)).toBeNull();
    expect(resolveLink("people/hiring", {}, LEGACY)).toBeNull();
    for (const areas of [LEGACY, WITH_HUBS]) {
      const real = new Set(["today", "everything", ...areas.map((a) => a.id)]);
      for (const first of knownFirstParts(areas)) {
        for (const path of [first, `${first}/something`, `${first}/00000000-0000-7000-8000-000000000001`]) {
          const to = resolveLink(path, {}, areas);
          if (to === null) continue;
          expect(real.has((to.split("?")[0] as string).split("/")[1] as string)).toBe(true);
          // Following the answer must not come back to the same address.
          expect(to).not.toBe(`/${path}`);
        }
      }
    }
  });

  it("reads a tab's name where a record's id would be", () => {
    expect(tabInAddress(people, "hiring")?.id).toBe("hiring");
    expect(tabInAddress(people, "00000000-0000-7000-8000-000000000001")).toBeUndefined();
    expect(tabInAddress(people, "a-record-slug")).toBeUndefined();
  });
});

describe("pins", () => {
  beforeEach(() => localStorage.clear());
  it("pins, unpins, keeps them per person, and stops when full", () => {
    expect(togglePin("u1", "village")).toBe("pinned");
    expect(JSON.parse(localStorage.getItem("px-pins-u1") ?? "[]")).toEqual(["village"]);
    expect(localStorage.getItem("px-pins-u2")).toBeNull();
    expect(togglePin("u1", "village")).toBe("unpinned");
    for (let i = 0; i < MAX_PINS; i++) expect(togglePin("u1", `area-${i}`)).toBe("pinned");
    expect(togglePin("u1", "one-too-many")).toBe("full");
  });
  it("survives a broken value in storage", () => {
    localStorage.setItem("px-pins-u3", "{not json");
    expect(togglePin("u3", "money")).toBe("pinned");
  });
});

describe("the simulation's opinion", () => {
  const defaults = {
    goal_odds: {
      status: "ok",
      card: {
        headline: "Over the next 2 months…",
        goals: [{ text: "130 new subscribers: 79% chance of reaching 127 by month 2." }],
        confidence: { level: "medium", firm_up: ["Record invoices paid on time."] },
      },
    },
    forecast: { result: { status: "needs_data" }, card: { headline: "There isn't enough on record to run this yet." } },
    cheapest_change: { status: "ok", text: "The smallest single move: raise new leads a week by 5%." },
  };
  it("reads what the engine answers today", () => {
    const [one, ...rest] = opinionsFrom(defaults);
    expect(rest).toEqual([]);
    expect(one).toMatchObject({
      say: "130 new subscribers: 79% chance of reaching 127 by month 2.",
      more: "The smallest single move: raise new leads a week by 5%.",
      trust: "medium",
      firmUp: "Record invoices paid on time.",
    });
  });
  it("reads a stored list of opinions, the shape automatic opinions will have", () => {
    const out = opinionsFrom({
      items: [{ id: "o1", sentence: "Cash is safe for three months.", confidence: "high" }, {}],
    });
    expect(out).toEqual([
      { key: "o1", say: "Cash is safe for three months.", more: undefined, trust: "high", firmUp: undefined },
    ]);
  });
  it("has nothing to say when there is no data, or a shape it does not know", () => {
    expect(opinionsFrom(undefined)).toEqual([]);
    expect(opinionsFrom("nonsense")).toEqual([]);
    expect(opinionsFrom({ goal_odds: { status: "needs_data", card: { headline: "Not enough." } } })).toEqual([]);
    expect(opinionsFrom({ something_new: 1 })).toEqual([]);
  });

  afterEach(() => vi.unstubAllGlobals());
  it("shows nothing at all on the cockpit when the server has no opinion", async () => {
    const fetched = vi.fn(
      async () => new Response(JSON.stringify({ goal_odds: { status: "needs_data" } }), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetched);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <QueryClientProvider client={client}>
        <Opinions bid="b1" />
      </QueryClientProvider>,
    );
    await waitFor(() => expect(fetched).toHaveBeenCalled());
    await waitFor(() => expect(client.isFetching()).toBe(0));
    expect(container).toBeEmptyDOMElement();
  });
  it("shows nothing when the call fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ detail: "Not found" }), { status: 404 })),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <QueryClientProvider client={client}>
        <Opinions bid="b1" />
      </QueryClientProvider>,
    );
    await waitFor(() => expect(client.isFetching()).toBe(0));
    expect(container).toBeEmptyDOMElement();
  });
});

describe("the ask box", () => {
  it("knows a what-if from anything else", () => {
    for (const q of [
      "What if we get 30% more leads?",
      "what happens if we raise prices",
      "Can we reach 100 leads?",
      "Should we hire a designer?",
    ])
      expect(isWhatIf(q)).toBe(true);
    for (const q of ["Remind me to call the bank", "What's on my agenda today?", "Find the supply agreement"])
      expect(isWhatIf(q)).toBe(false);
  });

  it("turns a stored exchange into an answer, and offers a person when it could not help", () => {
    const done = answerFromTurn("b1", {
      id: "t1",
      text: "Meet the team",
      status: "done",
      reply: "Booked.",
      results: [{ op: "schedule", ok: true, say: "Booked.", decision_id: "d9" }],
    });
    expect(done.outcome).toBe("done");
    expect(done.links[0]).toEqual({ label: "Waiting for your yes", to: "/b/b1/decisions/d9" });
    expect(done.lines).toEqual([]);

    const unsure = answerFromTurn("b1", { id: "t2", text: "Do my taxes", status: "asked", reply: "I can't yet." });
    expect(unsure.outcome).toBe("unsure");
    expect(unsure.links.at(-1)).toEqual({ label: "Give this to a person", to: "/b/b1/help" });

    // A status this screen has never heard of is still shown, in the server's words.
    const later = answerFromTurn("b1", { id: "t3", text: "x", status: "a_status_from_2031", reply: "Working on it." });
    expect(later.reply).toBe("Working on it.");
  });

  it("lays a long list-like answer out as a list, and leaves short ones alone", () => {
    expect(readable("I'll remind you: call the bank; tomorrow.")).toEqual({
      say: "I'll remind you: call the bank; tomorrow.",
      items: [],
      more: 0,
    });
    const long = `Coming up: ${Array.from({ length: 9 }, (_, i) => `Mon 28 Dec 2026 09:00 A meeting number ${i} with a long name`).join("; ")}`;
    const out = readable(long);
    expect(out.say).toBe("Coming up:");
    expect(out.items).toHaveLength(6);
    expect(out.more).toBe(3);
  });
});
