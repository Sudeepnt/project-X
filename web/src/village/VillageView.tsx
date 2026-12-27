/** The 3D village as a React component: the canvas, the labels over it and its controls. */
import { Home, Minus, Plus, RotateCw, Scan } from "lucide-react";
import { type ReactNode, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { cn } from "@/lib/cn";
import { canDraw, type House, type Landmark, type Road, type Tone, VillageScene } from "./scene";

export interface Place extends House {
  name: string;
  /** Said after the name for people who can't see the map, e.g. "3 waiting". */
  note?: string;
  /** A small number beside the name. */
  count?: number;
  /** Named before its neighbours when there isn't room for every name. */
  important?: boolean;
}
export interface Mark extends Landmark {
  name: string;
}

const DOT: Record<Tone, string> = {
  accent: "bg-primary text-primary-foreground",
  good: "bg-[#2b6847] text-white",
  warning: "bg-[#85540f] text-white",
  critical: "bg-destructive-solid text-white",
  quiet: "bg-accent text-foreground/80",
};

const isNight = () => document.documentElement.dataset.theme === "dark";

function useNight(): boolean {
  const [night, setNight] = useState(isNight);
  useEffect(() => {
    const watch = new MutationObserver(() => setNight(isNight()));
    watch.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => watch.disconnect();
  }, []);
  return night;
}

export function VillageView({
  places,
  marks,
  roads = [],
  selected,
  onSelect,
  inset,
  home,
  children,
  label,
}: {
  places: Place[];
  marks: Mark[];
  roads?: Road[];
  selected: string | null;
  onSelect: (id: string | null) => void;
  /** Pixels covered by panels on each side, so the view stays centred in what is left. */
  inset?: { left: number; right: number; bottom: number };
  home?: string;
  children?: ReactNode;
  label: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const scene = useRef<VillageScene | null>(null);
  const names = useRef(new Map<string, HTMLButtonElement>());
  const [hovered, setHovered] = useState<string | null>(null);
  const [drawable] = useState(canDraw);
  const night = useNight();
  const pick = useRef(onSelect);
  pick.current = onSelect;
  const drawn = useRef(false);
  const { left = 0, right = 0, bottom = 0 } = inset ?? {};
  const room = useRef({ left, right, bottom });
  room.current = { left, right, bottom };

  const all = useMemo(
    () => [
      ...places.map((p) => ({ id: p.id, rank: p.you ? 1 : p.signal ? 2 : p.important ? 3 : p.dim ? 9 : 6 })),
      ...marks.map((m) => ({ id: m.id, rank: 4 })),
    ],
    [places, marks],
  );
  const state = useRef({ all, selected, hovered });
  state.current = { all, selected, hovered };

  // Names follow the houses. The ones that matter most are placed first; a name that would cover another waits
  // until you come closer.
  const placeNames = useRef(() => {
    const s = scene.current;
    if (!s) return;
    const { all, selected, hovered } = state.current;
    const room = s.free;
    // The zoom buttons already have their corner.
    const put: [number, number, number, number][] = [[room.right - 34, room.bottom - 90, 40, 190]];
    const rows = all
      .map((a) => ({ ...a, pin: s.pin(a.id), rank: a.id === hovered ? -1 : a.id === selected ? 0 : a.rank }))
      .sort((a, b) => a.rank - b.rank || (a.pin?.distance ?? 0) - (b.pin?.distance ?? 0));
    for (const { id, pin, rank } of rows) {
      const el = names.current.get(id);
      if (!el) continue;
      const w = el.offsetWidth;
      const h = 26;
      const near = rank < 5 || (pin && pin.distance < 190);
      const free =
        pin?.visible &&
        near &&
        pin.x - w / 2 > room.left - 4 &&
        pin.x + w / 2 < room.right + 4 &&
        pin.y < room.bottom &&
        (rank <= 0 ||
          put.every(
            ([x, y, pw, ph]) => Math.abs(x - pin.x) > (w + pw) / 2 + 4 || Math.abs(y - pin.y) > (h + ph) / 2 + 3,
          ));
      el.style.visibility = free ? "visible" : "hidden";
      if (free && pin) {
        put.push([pin.x, pin.y, w, h]);
        el.style.transform = `translate(${Math.round(pin.x - w / 2)}px, ${Math.round(pin.y - h)}px)`;
        el.style.zIndex = rank <= 0 ? "3" : rank < 5 ? "2" : "1";
      }
    }
  });

  useEffect(() => {
    if (!drawable || !canvas.current) return;
    const s = new VillageScene(canvas.current, {
      onPick: (id) => pick.current(id),
      onHover: setHovered,
      onFrame: () => placeNames.current(),
      still: matchMedia("(prefers-reduced-motion: reduce)").matches,
    });
    scene.current = s;
    drawn.current = false;
    if (box.current) s.resize(box.current.clientWidth, box.current.clientHeight, room.current);
    return () => {
      s.dispose();
      scene.current = null;
    };
  }, [drawable]);

  useEffect(() => {
    scene.current?.set(places, marks, night);
  }, [places, marks, night]);
  useEffect(() => {
    scene.current?.setRoads(roads);
  }, [roads]);

  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const refit = () => scene.current?.resize(el.clientWidth, el.clientHeight, { left, right, bottom });
    const watch = new ResizeObserver(refit);
    watch.observe(el);
    refit();
    return () => watch.disconnect();
  }, [left, right, bottom]);

  // Arrive looking at the whole village; afterwards the camera only moves when you choose a house.
  const ready = places.length > 0 || marks.length > 0;
  useEffect(() => {
    if (!ready || drawn.current || !scene.current) return;
    drawn.current = true;
    scene.current.goTo(null, true);
  }, [ready]);
  useEffect(() => {
    if (selected && drawn.current) scene.current?.goTo(selected);
  }, [selected]);
  // biome-ignore lint/correctness/useExhaustiveDependencies: a new hover or selection reorders the names
  useEffect(() => scene.current?.refresh(), [hovered, selected]);

  return (
    <section ref={box} className="relative h-full w-full overflow-hidden" aria-label={label}>
      {drawable ? (
        <canvas ref={canvas} className="absolute inset-0 size-full touch-none outline-none" aria-hidden />
      ) : (
        <p className="absolute inset-x-0 top-1/3 mx-auto max-w-sm text-center text-sm text-muted-foreground">
          This browser can't draw the village in 3D. Everything in it is in the list.
        </p>
      )}
      {drawable ? (
        <div className="pointer-events-none absolute inset-0">
          {[...places, ...marks].map((p) => {
            const place = "plot" in p ? p : null;
            return (
              <button
                key={p.id}
                ref={(el) => {
                  if (el) names.current.set(p.id, el);
                  else names.current.delete(p.id);
                }}
                type="button"
                onClick={() => onSelect(p.id)}
                aria-label={place?.note ? `${p.name}, ${place.note}` : p.name}
                style={{ visibility: "hidden" }}
                className={cn(
                  "pointer-events-auto absolute top-0 left-0 inline-flex h-[26px] max-w-[190px] items-center gap-1.5 rounded-full px-2.5 text-xs font-medium shadow-xs",
                  p.id === selected
                    ? "bg-primary text-primary-foreground"
                    : place
                      ? "bg-card/92 text-foreground ring-1 ring-border"
                      : "bg-foreground text-background",
                  place?.dim && p.id !== selected && "opacity-60",
                )}
              >
                <span className="truncate">{place?.you ? `${p.name} (you)` : p.name}</span>
                {place?.count ? (
                  <span
                    className={cn(
                      "tabular -mr-1 rounded-full px-1.5 text-xs leading-[18px]",
                      DOT[place.signal ?? "quiet"],
                    )}
                  >
                    {place.count}
                  </span>
                ) : null}
              </button>
            );
          })}
        </div>
      ) : null}
      {children}
      {drawable ? (
        <div
          className="absolute z-10 flex flex-col overflow-hidden rounded-xl bg-card shadow-md ring-1 ring-border"
          style={{ right: right + 16, bottom: bottom + 16 }}
        >
          {(
            [
              ["Closer", <Plus key="i" className="size-4" />, () => scene.current?.zoom(0.7)],
              ["Further away", <Minus key="i" className="size-4" />, () => scene.current?.zoom(1.4)],
              ["Turn", <RotateCw key="i" className="size-4" />, () => scene.current?.turn()],
              ["Whole village", <Scan key="i" className="size-4" />, () => scene.current?.goTo(null)],
              ...(home
                ? [["Your house", <Home key="i" className="size-4" />, () => scene.current?.goTo(home)] as const]
                : []),
            ] as const
          ).map(([name, icon, go]) => (
            <button
              key={name}
              type="button"
              onClick={go}
              title={name}
              aria-label={name}
              className="p-2.5 text-foreground/80 hover:bg-muted hover:text-foreground"
            >
              {icon}
            </button>
          ))}
        </div>
      ) : null}
    </section>
  );
}
