/**
 * Cards that move. When a card changes column it flies there over the others; when its neighbours leave it slides up.
 * A new one fades in. Nothing moves for someone who asks their device for less motion.
 */
import { type RefObject, useLayoutEffect, useRef } from "react";

interface Place {
  column: string;
  /** Inside the column's own scroll, so scrolling a column is not a move. */
  top: number;
  left: number;
}
const EASE = "cubic-bezier(0.22, 0.8, 0.24, 1)";

/** `what` is the data the cards come from: a new one is the moment to look for moves. */
export function useGlide(board: RefObject<HTMLElement | null>, what: unknown) {
  const last = useRef<Map<string, Place> | null>(null);
  // biome-ignore lint/correctness/useExhaustiveDependencies: new data is the reason to look for moves
  useLayoutEffect(() => {
    const root = board.current;
    if (!root) return;
    const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const box = root.getBoundingClientRect();
    const before = last.current;
    const now = new Map<string, Place>();
    const lists = new Map<string, HTMLElement>();
    for (const list of root.querySelectorAll<HTMLElement>("[data-column]")) lists.set(list.dataset.column ?? "", list);
    for (const [column, list] of lists) {
      const area = list.getBoundingClientRect();
      for (const card of list.querySelectorAll<HTMLElement>("[data-card]")) {
        const key = card.dataset.card ?? "";
        const r = card.getBoundingClientRect();
        const place = { column, top: r.top - area.top + list.scrollTop, left: r.left - area.left };
        now.set(key, place);
        if (!before || still || typeof card.animate !== "function") continue;
        const was = before.get(key);
        if (!was) {
          card.animate(
            [
              { opacity: 0, transform: "translateY(8px)" },
              { opacity: 1, transform: "none" },
            ],
            { duration: 280, easing: EASE },
          );
          continue;
        }
        if (was.column === column) {
          const dy = was.top - place.top;
          if (Math.abs(dy) > 1) {
            card.animate([{ transform: `translateY(${dy}px)` }, { transform: "none" }], {
              duration: 420,
              easing: EASE,
            });
          }
          continue;
        }
        const from = lists.get(was.column);
        if (!from) continue;
        const old = from.getBoundingClientRect();
        // Where it was in view: a card that had been scrolled out leaves from the edge of its column.
        const y = old.top + Math.min(Math.max(was.top - from.scrollTop, 0), Math.max(old.height - r.height, 0));
        fly(root, box, card, r, old.left + was.left - r.left, y - r.top);
      }
    }
    last.current = now;
  }, [what]);
}

/** The columns cut off what leaves them, so a copy makes the way over the board while the card itself waits unseen. */
function fly(root: HTMLElement, box: DOMRect, card: HTMLElement, r: DOMRect, dx: number, dy: number) {
  const copy = card.cloneNode(true) as HTMLElement;
  copy.removeAttribute("data-card");
  copy.setAttribute("aria-hidden", "true");
  copy.inert = true;
  Object.assign(copy.style, {
    position: "absolute",
    left: `${r.left - box.left}px`,
    top: `${r.top - box.top}px`,
    width: `${r.width}px`,
    height: `${r.height}px`,
    margin: "0",
    listStyle: "none",
    zIndex: "30",
    pointerEvents: "none",
    boxShadow: "0 12px 32px rgb(0 0 0 / 0.16)",
  });
  root.appendChild(copy);
  card.style.visibility = "hidden";
  const done = () => {
    copy.remove();
    card.style.visibility = "";
  };
  const move = copy.animate(
    [
      { transform: `translate(${dx}px, ${dy}px) rotate(0deg)` },
      { transform: `translate(${dx * 0.45}px, ${dy * 0.45 - 10}px) rotate(1.2deg)`, offset: 0.5 },
      { transform: "none" },
    ],
    { duration: 720, easing: EASE },
  );
  move.onfinish = done;
  move.oncancel = done;
}
