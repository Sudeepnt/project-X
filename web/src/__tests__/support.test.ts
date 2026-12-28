import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resolveLink, visibleAreas } from "@/cockpit/places";
import type { Message } from "@/hubs/support/types";
import { isLate, promise, whose } from "@/hubs/support/words";
import { formatWait } from "@/lib/format";
import { matching } from "@/publicpages/help";

const said = (m: Partial<Message>): Message =>
  ({ id: "1", direction: "out", author: "person", author_name: "", user_id: null, body: "", ...m }) as Message;

describe("who said it", () => {
  it("names the customer, me, my team, our people and the AI", () => {
    expect(whose(said({ direction: "in", author: "customer", author_name: "Lena" }), "me", "Someone")).toBe("Lena");
    expect(whose(said({ direction: "in", author: "customer" }), "me", null)).toBe("The customer");
    expect(whose(said({ user_id: "me", author_name: "Mira" }), "me", null)).toBe("You");
    expect(whose(said({ user_id: "you", author_name: "Sam" }), "me", null)).toBe("Sam");
    expect(whose(said({ author: "projectx", author_name: "Asha" }), "me", null)).toBe("Asha, Project X team");
    // Also when I said yes to it: the words are the AI's.
    expect(whose(said({ author: "ai", user_id: "me" }), "me", null)).toBe("Your AI");
  });
});

describe("the promise", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-28T12:00:00Z"));
  });
  afterEach(() => vi.useRealTimers());
  it("counts down, then says how late", () => {
    expect(promise("2026-12-28T12:45:00Z")).toBe("In 45 min");
    expect(promise("2026-12-28T07:00:00Z")).toBe("5 h late");
    expect(isLate({ status: "open", sla_due_at: "2026-12-28T11:59:00Z" })).toBe(true);
    expect(isLate({ status: "waiting", sla_due_at: "2026-12-28T11:59:00Z" })).toBe(false); // it is their turn
    expect(isLate({ status: "open", sla_due_at: null })).toBe(false);
  });
  it("is no more exact than anybody needs", () => {
    expect([0, 20, 125, 60 * 27 + 40, 60 * 100].map(formatWait)).toEqual([
      "under a minute",
      "20 min",
      "2 h 5 min",
      "28 h",
      "4 days",
    ]);
  });
});

describe("where support lives", () => {
  const T = "01a2bb5e-07cb-729c-b321-27a7e9a5aeae";
  it("opens old addresses of a question in Support", () => {
    expect(resolveLink(`/operations/tickets/${T}`)).toBe(`/support/${T}`);
    expect(resolveLink("/operations/tickets")).toMatch(/^\/support/);
  });
  it("lets everybody in the business write to us, also someone let into one part", () => {
    const seen = visibleAreas({ areas: ["finance"], role: "viewer" } as never).map((a) => a.id);
    expect(seen).toContain("ask-us");
    expect(seen).not.toContain("support");
  });
});

describe("finding an answer on the help page", () => {
  const all = [
    { id: "1", title: "Which grind for which brewer", body: "Moka pot: fine, like table salt." },
    { id: "2", title: "Pause or move your delivery", body: "Write to us before Thursday noon." },
  ];
  it("looks in the title and in the words, and shows all of it before anything is typed", () => {
    expect(matching(all, "  ").map((a) => a.id)).toEqual(["1", "2"]);
    expect(matching(all, "MOKA").map((a) => a.id)).toEqual(["1"]);
    expect(matching(all, "delivery thursday").map((a) => a.id)).toEqual(["2"]);
    expect(matching(all, "refund")).toEqual([]);
  });
});
