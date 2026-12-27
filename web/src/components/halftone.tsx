/**
 * A landscape printed in dots: hills, a low sun, a few houses. It stands behind sign-in and the pages people outside
 * open. Drawn once in code, so there is no picture to load, and it takes the ink of light or dark by itself.
 */
import { cn } from "@/lib/cn";

const COLS = 168;
const ROWS = 126;
const CELL = 10;
const SIZES = 9;
/** Where the houses stand. The outer two only show on a wide page; the rest are inside even the narrowest crop. */
const HOUSES = [0.04, 0.27, 0.37, 0.49, 0.76, 0.95];

const ridge = (u: number, base: number, swing: number, wide: number, shift: number) =>
  base + swing * Math.sin(u * wide + shift) + swing * 0.28 * Math.sin(u * wide * 3.1 + shift * 2);
const middle = (u: number) => ridge(u, 0.66, 0.05, 4.6, 2.2);

/** How much ink a spot takes, 0 to 1. */
function ink(u: number, v: number): number {
  const far = ridge(u, 0.5, 0.07, 5.2, 0.4);
  const near = ridge(u, 0.86, 0.05, 3.4, 4.1);
  if (v > near) return Math.min(0.92, 0.68 + (v - near) * 1.3);
  for (const h of HOUSES) {
    const foot = middle(h) + 0.012;
    const dx = (u - h) * (COLS / ROWS);
    const up = foot - v;
    if (Math.abs(dx) < 0.034 && up > 0 && up < 0.062)
      return Math.abs(dx) < 0.011 && up > 0.018 && up < 0.046 ? 0 : 0.95;
    if (up >= 0.062 && up < 0.106 && Math.abs(dx) < 0.048 - (up - 0.062)) return 0.95;
  }
  if (v > middle(u)) return 0.4 + (v - middle(u)) * 0.85;
  if (v > far) return 0.2 + (v - far) * 0.7;
  const sun = Math.hypot((u - 0.66) * (COLS / ROWS), v - 0.4);
  if (sun < 0.1) return 0;
  // The sky fades to clean paper at the top, where the words stand.
  return Math.max(0, (v - 0.24) * 0.62 - Math.max(0, 0.22 - sun) * 0.5);
}

const DOTS: string[] = (() => {
  const paths = Array.from({ length: SIZES }, () => "");
  for (let r = 0; r < ROWS; r++)
    for (let c = 0; c < COLS; c++) {
      const x = (c + (r % 2 ? 0.75 : 0.25)) / COLS;
      const y = (r + 0.5) / ROWS;
      const size = Math.round(ink(x, y) * SIZES);
      if (size > 0)
        paths[Math.min(size, SIZES) - 1] += `M${Math.round(x * COLS * CELL)} ${Math.round(y * ROWS * CELL)}h0`;
    }
  return paths;
})();

export function Halftone({ className }: { className?: string }) {
  return (
    <svg
      viewBox={`0 0 ${COLS * CELL} ${ROWS * CELL}`}
      preserveAspectRatio="xMidYMax slice"
      aria-hidden="true"
      className={cn("pointer-events-none select-none", className)}
    >
      <g fill="none" stroke="currentColor" strokeLinecap="round">
        {DOTS.map((d, i) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: nine fixed dot sizes
          <path key={i} d={d} strokeWidth={1.2 + (i / (SIZES - 1)) * 8} />
        ))}
      </g>
    </svg>
  );
}
