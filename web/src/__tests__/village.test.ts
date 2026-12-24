import { describe, expect, it } from "vitest";
import { extent, hash, plotAt, SQUARE, streetRadius } from "@/village/layout";
import type { DealStatus } from "@/village/types";
import { DEAL, listOf, storeys, waited } from "@/village/words";

describe("the street plan", () => {
  const plots = Array.from({ length: 1000 }, (_, i) => plotAt(i));

  it("gives a thousand houses room: none overlap, and none stand on a street, a lane or the square", () => {
    let closest = Number.POSITIVE_INFINITY;
    let middle = Number.POSITIVE_INFINITY;
    let lane = Number.POSITIVE_INFINITY;
    let street = Number.POSITIVE_INFINITY;
    plots.forEach((a, i) => {
      const r = Math.hypot(a.x, a.z);
      middle = Math.min(middle, r);
      lane = Math.min(lane, Math.abs(a.x), Math.abs(a.z));
      street = Math.min(street, Math.abs(r - streetRadius(a.ring)));
      for (const b of plots.slice(i + 1)) closest = Math.min(closest, Math.hypot(a.x - b.x, a.z - b.z));
    });
    expect(closest).toBeGreaterThan(7); // a house with its eaves is under 7 across
    expect(middle).toBeGreaterThan(SQUARE + 4);
    expect(lane).toBeGreaterThan(4);
    expect(street).toBeCloseTo(6.4);
  });

  it("turns every front door to its own street", () => {
    for (const p of plots.slice(0, 120)) {
      const door = Math.hypot(p.x + Math.sin(p.turn), p.z + Math.cos(p.turn));
      const street = streetRadius(p.ring);
      expect(Math.abs(door - street)).toBeLessThan(Math.abs(Math.hypot(p.x, p.z) - street));
    }
  });

  it("fills in all round the square from the first few houses", () => {
    const quarters = new Set(plots.slice(0, 4).map((p) => `${p.x > 0}${p.z > 0}`));
    expect(quarters.size).toBe(4);
  });

  it("grows the green only when it has to", () => {
    expect(extent([]).rings).toBe(1);
    expect(extent([3, 0]).radius).toBe(extent([0]).radius);
    expect(extent([400]).radius).toBeGreaterThan(extent([10]).radius);
  });

  it("keeps a house's looks the same every time", () => {
    expect(hash("a-house", 1)).toBe(hash("a-house", 1));
    expect(hash("a-house", 1)).not.toBe(hash("a-house", 2));
    expect(hash("x")).toBeLessThan(1);
  });
});

describe("village words", () => {
  it("has words for every state a deal can be in", () => {
    const all: DealStatus[] = ["talking", "offered", "agreed", "signed", "paid", "closed", "cancelled", "disputed"];
    for (const s of all) expect(DEAL[s].label).toBeTruthy();
  });

  it("says waiting times the way people do", () => {
    expect([0, 45, 120, 184, 1500, 3000].map(waited)).toEqual([
      "just now",
      "45 min",
      "2 h",
      "3 h 4 min",
      "1 day",
      "2 days",
    ]);
  });

  it("builds taller houses for businesses that have done more", () => {
    expect([0, 2, 9].map(storeys)).toEqual([1, 2, 3]);
  });

  it("reads lists the way people type them", () => {
    expect(listOf(" logo design, branding,\n seo ,")).toEqual(["logo design", "branding", "seo"]);
  });
});
