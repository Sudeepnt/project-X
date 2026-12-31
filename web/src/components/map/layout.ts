/** Where each box goes: from the client on the left to what hangs on it, worked out by Dagre (MIT). */
import { Graph, layout } from "@dagrejs/dagre";
import { detailsOf, drawn, nameOf, shownKinds, shownLinks } from "./edit";
import type { Editing } from "./types";

export const WIDTH = 216;
const BESIDE = 9; // the arrow ends beside the dot, not under it
const NOWHERE = { way: [], words: { x: 0, y: 0 } };
export const MOST_LINES = 5;

export interface Box {
  key: string;
  own: boolean;
  title: string;
  sub: string;
  /** The own details, the first few by name. */
  lines: string[];
  more: number;
  x: number;
  y: number;
  height: number;
}
interface Point {
  x: number;
  y: number;
}
export interface Line {
  id: string;
  from: string;
  to: string;
  own: boolean;
  label: string;
  /** The way it goes, round the boxes between, from the left box to the right one. */
  way: Point[];
  /** Where its words stand. */
  words: Point;
}

export const heightOf = (lines: number, more: number) => 58 + (lines ? 12 + (lines + (more ? 1 : 0)) * 20 : 0);

export function draw(e: Editing): { boxes: Box[]; lines: Line[] } {
  const kinds = [
    ...drawn(e).map((b) => ({ key: b.kind, own: false })),
    ...shownKinds(e.shape).map((k) => ({ key: k.key, own: true })),
  ];
  const boxes = kinds.map(({ key, own }): Box => {
    const details = detailsOf(e.shape, key).filter((d) => !d.hidden);
    const lines = details.slice(0, MOST_LINES).map((d) => d.title);
    const more = details.length - lines.length;
    const n = e.records[key] ?? 0;
    const sub = own ? (n === 1 ? "1 record" : `${n.toLocaleString()} records`) : "Built in";
    return { key, own, title: nameOf(e, key).many, sub, lines, more, x: 0, y: 0, height: heightOf(lines.length, more) };
  });
  const there = new Set(boxes.map((b) => b.key));
  const lines: Line[] = shownLinks(e.shape)
    .filter((x) => there.has(x.of) && there.has(x.to))
    .map((x) => ({ id: x.id, from: x.of, to: x.to, own: true, label: x.title, ...NOWHERE }));
  for (const b of drawn(e)) {
    for (const to of b.links_to) {
      if (there.has(to) && to !== b.kind)
        lines.push({ id: `${b.kind}-${to}`, from: b.kind, to, own: false, label: "", ...NOWHERE });
    }
  }
  const g = new Graph({ multigraph: true });
  g.setGraph({ rankdir: "LR", nodesep: 28, ranksep: 96, marginx: 16, marginy: 16 });
  g.setDefaultEdgeLabel(() => ({}));
  for (const b of boxes) g.setNode(b.key, { width: WIDTH, height: b.height });
  // What hangs on a thing is drawn after it: a case belongs to a client, so the client comes first.
  for (const l of lines) {
    const width = l.label ? Math.min(l.label.length * 7 + 16, 180) : 0;
    g.setEdge(l.to, l.from, { width, height: l.label ? 22 : 0, labelpos: "c", weight: l.own ? 2 : 1 }, l.id);
  }
  layout(g);
  for (const b of boxes) {
    const at = g.node(b.key) as { x: number; y: number };
    b.x = at.x - WIDTH / 2;
    b.y = at.y - b.height / 2;
  }
  const at = new Map(boxes.map((b) => [b.key, b]));
  for (const l of lines) {
    const { points, x, y } = g.edge(l.to, l.from, l.id) as { points: Point[] } & Point;
    const [a, z] = [at.get(l.to), at.get(l.from)] as [Box, Box];
    const [left, right, between] = a.x <= z.x ? [a, z, points] : [z, a, [...points].reverse()];
    const arrow = (box: Box) => (l.own && box.key === l.to ? BESIDE : 0);
    l.way = [
      { x: left.x + WIDTH + arrow(left), y: left.y + left.height / 2 },
      ...between.slice(1, -1),
      { x: right.x - arrow(right), y: right.y + right.height / 2 },
    ];
    const mid = l.way[Math.floor(l.way.length / 2)] as Point;
    l.words = l.label ? { x, y } : mid;
  }
  return { boxes, lines };
}

/** A smooth line through its points, level where it leaves a box and where it arrives. */
export function pathOf(way: Point[]): string {
  const [first, ...rest] = way;
  if (!first) return "";
  let from = first;
  let path = `M${first.x},${first.y}`;
  for (const p of rest) {
    const half = (p.x - from.x) / 2;
    path += ` C${from.x + half},${from.y} ${p.x - half},${p.y} ${p.x},${p.y}`;
    from = p;
  }
  return path;
}
