import { describe, expect, it } from "vitest";
import { countries, currencies } from "@/lib/world";

describe("countries and currencies", () => {
  it("lists today's countries once, by name", () => {
    const all = countries("en");
    const codes = all.map((c) => c.code);
    expect(codes).toEqual(expect.arrayContaining(["GB", "IN", "US", "DE", "BR", "NG"]));
    for (const old of ["UK", "DD", "SU", "EU", "ZZ"]) expect(codes).not.toContain(old);
    expect(new Set(codes).size).toBe(codes.length);
    expect(all.length).toBeGreaterThan(230);
  });
  it("puts the usual currencies first and leaves none out", () => {
    const { common, others } = currencies("en");
    expect(common[0]?.name).toBe("US Dollar");
    expect(others.map((c) => c.code)).toEqual(expect.arrayContaining(["BRL", "NGN", "ZAR"]));
  });
});
