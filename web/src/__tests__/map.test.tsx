import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  between,
  dropDetail,
  dropKind,
  dropLink,
  guessMany,
  moveDetail,
  newAction,
  newDetail,
  newKind,
  newLink,
  putAction,
  putDetail,
  putKind,
  putLink,
  shownLinks,
} from "@/components/map/edit";
import { MapEditor } from "@/components/map/editor";
import { draw, pathOf } from "@/components/map/layout";
import type { Editing, Shape } from "@/components/map/types";
import { changed, inWords } from "@/components/own/values";
import { recordPath } from "@/hubs/registry";

const EMPTY: Shape = { kinds: [], links: [], extras: [], shown: [] };
const state = { ...newDetail("State", "choice"), key: "state", stands: true };
const court = { ...newDetail("Court"), key: "court" };
const kase = { ...newKind("Case"), key: "own_case", many: "Cases", details: [state, court] };
const hearing = { ...newKind("Hearing"), key: "own_hearing", many: "Hearings" };
const toClient = { ...newLink("own_case", "client"), title: "Client", back: "Cases" };
const toCase = { ...newLink("own_hearing", "own_case"), title: "Case", back: "Hearings" };
const firm: Shape = { ...EMPTY, kinds: [kase, hearing], links: [toClient, toCase] };

const built = (kind: string, title: string, links_to: string[] = []) => ({
  kind,
  title,
  many: `${title}s`,
  what: "",
  department: "gtm",
  drawn: true,
  links_to,
  details: ["name"],
});
const editing = (shape: Shape, more: Partial<Editing> = {}): Editing => ({
  version: 1,
  rev: 0,
  shape,
  published: [],
  records: { own_case: 3 },
  built_in: [
    built("client", "Client"),
    built("deal", "Deal", ["client"]),
    built("invoice", "Invoice", ["client", "deal"]),
    { ...built("post", "Post"), drawn: false },
  ],
  draft: null,
  departments: [{ key: "ops", title: "Work and support" }],
  names: { own_case: "Case" },
  ...more,
});

describe("changing a map", () => {
  it("keeps a link from an own thing's side, whichever way it is drawn", () => {
    expect(between("own_case", "client")).toEqual({ of: "own_case", to: "client" });
    expect(between("client", "own_case")).toEqual({ of: "own_case", to: "client" });
    expect(between("client", "deal")).toBeNull();
  });
  it("takes a thing's links with it", () => {
    const after = dropKind(firm, "own_case");
    expect(after.kinds.map((k) => k.key)).toEqual(["own_hearing"]);
    expect(after.links).toEqual([]);
  });
  it("lets only one detail say where it stands", () => {
    const after = putDetail(firm, "own_case", { ...newDetail("Step", "choice"), stands: true });
    expect(after.kinds[0]?.details.filter((d) => d.stands).map((d) => d.title)).toEqual(["Step"]);
  });
  it("leaves no action that has nothing to do any more", () => {
    const close = { ...newAction(), title: "Close", sets: [{ detail: "state", how: "value" as const, value: "x" }] };
    const both = {
      ...newAction(),
      title: "Move",
      sets: [...close.sets, { detail: "court", how: "ask" as const, value: null }],
    };
    const adds = { ...newAction(), title: "Add a hearing", adds: { link: toCase.key, sets: [] } };
    const s = [close, both, adds].reduce((x, a) => putAction(x, "own_case", a), firm);
    expect(dropDetail(s, "own_case", state.id).kinds[0]?.actions.map((a) => a.title)).toEqual([
      "Move",
      "Add a hearing",
    ]);
    expect(dropLink(s, toCase.id).kinds[0]?.actions.map((a) => a.title)).toEqual(["Close", "Move"]);
  });
  it("moves a detail past the hidden ones", () => {
    const s = putKind(firm, { ...kase, details: [state, { ...newDetail("Old"), hidden: true }, court] });
    expect(moveDetail(s, "own_case", court.id, -1).kinds[0]?.details.map((d) => d.title)).toEqual([
      "Court",
      "Old",
      "State",
    ]);
    expect(moveDetail(s, "own_case", state.id, -1)).toBe(s);
  });
  it("adds own details to a built-in thing, and leaves nothing behind when they go", () => {
    const d = newDetail("File number");
    const s = putDetail(firm, "client", d);
    expect(s.extras).toEqual([{ kind: "client", details: [d] }]);
    expect(dropDetail(s, "client", d.id).extras).toEqual([]);
  });
  it("shows no link to a thing that was taken out", () => {
    const s = putKind(firm, { ...kase, hidden: true });
    expect(shownLinks(putLink(s, toClient))).toEqual([]);
  });
  it("guesses what several are called", () => {
    expect(["Case", "Property", "Brief", "Batch"].map(guessMany)).toEqual(["Cases", "Properties", "Briefs", "Batches"]);
  });
});

describe("the picture", () => {
  it("puts what belongs to a thing to the right of it, with no two boxes on one spot", () => {
    const { boxes, lines } = draw(editing(firm));
    const at = (key: string) => boxes.find((b) => b.key === key) as (typeof boxes)[number];
    expect(at("client").x).toBeLessThan(at("own_case").x);
    expect(at("own_case").x).toBeLessThan(at("own_hearing").x);
    expect(new Set(boxes.map((b) => `${b.x},${b.y}`)).size).toBe(boxes.length);
    expect(boxes.map((b) => b.key)).not.toContain("post");
    for (const l of lines) {
      const xs = l.way.map((p) => p.x);
      expect(xs).toEqual([...xs].sort((a, b) => a - b));
      expect(pathOf(l.way)).toMatch(/^M[\d.]+,[\d.]+ C/);
    }
  });
});

describe("values", () => {
  const d = (type: Parameters<typeof newDetail>[1], more = {}) => ({ ...newDetail("It", type), ...more });
  it("reads as a person writes it", () => {
    expect(inWords(d("yes_no"), false, [])).toBe("No");
    expect(inWords(d("money"), { minor: 25000, currency: "USD" }, [])).toMatch(/250/);
    expect(inWords(d("choice", { choices: [{ key: "a", title: "Open" }] }), "a", [])).toBe("Open");
    expect(inWords(d("member"), "1", [{ id: "1", name: "Asha" }])).toBe("Asha");
    expect(inWords(d("text"), null, [])).toBe("");
  });
  it("sends only what changed, and an emptied field as empty", () => {
    expect(changed({ a: "1", b: "2" }, { a: "1", b: "", c: null, d: true })).toEqual({ b: null, d: true });
  });
  it("opens every own thing in one place", () => {
    expect(recordPath("b1", "own_case", "r1")).toBe("/b/b1/own/r1");
  });
});

describe("the editor", () => {
  afterEach(() => vi.unstubAllGlobals());

  function show(answers: Record<string, unknown>) {
    const sent: { method: string; url: string; body: unknown }[] = [];
    vi.stubGlobal(
      "matchMedia",
      vi.fn(() => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() })),
    );
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const method = init?.method ?? "GET";
        sent.push({ method, url: String(url), body: init?.body ? JSON.parse(String(init.body)) : undefined });
        const found = answers[`${method} ${url}`] ?? answers[String(url)];
        return new Response(JSON.stringify(found ?? {}), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      }),
    );
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MapEditor base="/map/edit" side="projectx" />
      </QueryClientProvider>,
    );
    return sent;
  }

  it("is a list on a phone, and keeps a new detail as a draft", async () => {
    const after = editing(putDetail(firm, "own_case", { ...newDetail("Judge"), key: "judge" }), { rev: 1 });
    const sent = show({ "GET /map/edit": editing(firm), "PUT /map/edit": after });
    fireEvent.click(await screen.findByRole("button", { name: /^Cases/ }));
    const sheet = await screen.findByRole("dialog");
    fireEvent.click(within(sheet).getByRole("button", { name: "Add a detail" }));
    fireEvent.change(await screen.findByLabelText("What is it called?"), { target: { value: " Judge " } });
    fireEvent.click(screen.getByRole("button", { name: "Add detail" }));
    await waitFor(() => expect(sent.some((s) => s.method === "PUT")).toBe(true));
    const body = sent.find((s) => s.method === "PUT")?.body as { shape: Shape; rev: number };
    expect(body.rev).toBe(0);
    expect(body.shape.kinds[0]?.details.map((d) => d.title)).toEqual(["State", "Court", "Judge"]);
    expect(await screen.findByRole("button", { name: /^Judge/ })).toBeTruthy(); // back on the thing, with it there
  });

  it("asks the owner instead of publishing what takes records out of sight", async () => {
    const draft = { side: "projectx" as const, by: "Asha", at: null, asked: null };
    show({
      "/map/edit": editing(firm, { rev: 2, draft }),
      "/map/edit/changes": {
        changes: [{ text: "“Case” is taken out. Its 3 records are kept.", stop: false, needs_owner: true }],
        can_publish: true,
        asks_owner: true,
      },
    });
    fireEvent.click(await screen.findByRole("button", { name: "Check and publish" }));
    expect(await screen.findByText(/Its 3 records are kept/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Ask the owner" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Publish" })).toBeNull();
  });
});
