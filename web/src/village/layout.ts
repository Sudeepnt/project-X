/**
 * The street plan: which plot is where. A plot number always gives the same place, so a house never moves when
 * others join or leave. Ring streets around a square, crossed by four lanes; houses stand on both sides of a ring
 * and face it.
 */

export interface Plot {
  x: number;
  z: number;
  /** Rotation around the vertical axis: the front door looks at its street. */
  turn: number;
}

export const SQUARE = 12;
const FIRST_STREET = 25;
const STREET_GAP = 24;
const FRONT = 6.4;
const WIDTH = 9.2;
const LANE = 6.2;

/** The middle line of a ring street, counted from the square. */
export const streetRadius = (ring: number): number => FIRST_STREET + ring * STREET_GAP;

function row(radius: number, faces: 1 | -1): Plot[] {
  const plots: Plot[] = [];
  // Each quarter between two lanes gets as many plots as fit, evenly spread.
  const margin = LANE / radius;
  const span = Math.PI / 2 - 2 * margin;
  const count = Math.max(1, Math.floor((span * radius) / WIDTH));
  for (let q = 0; q < 4; q++) {
    for (let i = 0; i < count; i++) {
      const a = (q * Math.PI) / 2 + margin + (span * (i + 0.5)) / count;
      const x = Math.cos(a) * radius;
      const z = Math.sin(a) * radius;
      // The model's front is +z. Inner rows look outwards at the street, outer rows look back at it.
      plots.push({ x, z, turn: Math.atan2(x * faces, z * faces) });
    }
  }
  return plots;
}

/** Fill a row all the way round as it grows, instead of from one end: neighbours take turns between quarters. */
function spread(plots: Plot[]): Plot[] {
  const per = plots.length / 4;
  const order = Array.from({ length: per }, (_, i) => i).sort(
    (a, b) => Math.abs(a - (per - 1) / 2) - Math.abs(b - (per - 1) / 2) || a - b,
  );
  return order.flatMap((i) => [0, 2, 1, 3].map((q) => plots[q * per + i] as Plot));
}

const rings: Plot[][] = [];
function ringPlots(ring: number): Plot[] {
  const known = rings[ring];
  if (known) return known;
  const r = streetRadius(ring);
  const made = [...spread(row(r - FRONT, 1)), ...spread(row(r + FRONT, -1))];
  rings[ring] = made;
  return made;
}

export function plotAt(index: number): Plot & { ring: number } {
  let left = index;
  for (let ring = 0; ; ring++) {
    const plots = ringPlots(ring);
    if (left < plots.length) return { ...(plots[left] as Plot), ring };
    left -= plots.length;
  }
}

/** How many ring streets are needed for the furthest plot in use, and how far the green reaches. */
export function extent(indexes: number[]): { rings: number; radius: number } {
  const last = indexes.length ? Math.max(...indexes) : 0;
  const count = plotAt(last).ring + 1;
  return { rings: count, radius: streetRadius(count - 1) + FRONT + 12 };
}

/** A steady number in [0, 1) from any text: a house keeps its colours and shape. */
export function hash(text: string, salt = 0): number {
  let h = 2166136261 ^ salt;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  h = Math.imul(h ^ (h >>> 15), 2246822507);
  h = Math.imul(h ^ (h >>> 13), 3266489909);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}
