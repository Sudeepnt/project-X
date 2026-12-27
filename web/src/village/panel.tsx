/** The panels that sit over the village: beside it on a computer, under it on a phone. */
import { X } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { cn } from "@/lib/cn";

const SMALL = "(max-width: 860px)";
export function useSmall(): boolean {
  const [small, setSmall] = useState(() => matchMedia(SMALL).matches);
  useEffect(() => {
    const mq = matchMedia(SMALL);
    const on = () => setSmall(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return small;
}

export function Panel({
  side,
  title,
  subtitle,
  onClose,
  header,
  footer,
  children,
}: {
  side: "left" | "right";
  title?: ReactNode;
  subtitle?: ReactNode;
  onClose?: () => void;
  header?: ReactNode;
  footer?: ReactNode;
  children: ReactNode;
}) {
  return (
    <aside
      className={cn(
        "absolute z-20 flex flex-col overflow-hidden bg-panel shadow-[var(--shadow-md)] ring-1 ring-hairline",
        "inset-x-0 bottom-0 h-[52%] rounded-t-[20px] min-[861px]:inset-x-auto min-[861px]:top-4 min-[861px]:bottom-4 min-[861px]:h-auto min-[861px]:w-[360px] min-[861px]:rounded-[18px]",
        side === "left" ? "min-[861px]:left-4" : "min-[861px]:right-4",
      )}
    >
      {title ? (
        <div className="flex items-start justify-between gap-3 px-5 pt-4 pb-3">
          <div className="min-w-0">
            <h2 className="text-[17px] font-semibold leading-snug tracking-[-0.02em]">{title}</h2>
            {subtitle ? <div className="mt-0.5 text-[13px] text-muted">{subtitle}</div> : null}
          </div>
          {onClose ? (
            <button
              type="button"
              onClick={onClose}
              aria-label="Close"
              className="-mt-1 -mr-2 flex size-9 shrink-0 items-center justify-center rounded-control text-muted hover:bg-fill-2 hover:text-text pointer-coarse:size-11"
            >
              <X className="size-4" />
            </button>
          ) : null}
        </div>
      ) : null}
      {header}
      <div className="min-h-0 flex-1 overflow-y-auto px-5 pb-5">{children}</div>
      {footer ? <div className="px-5 py-3 shadow-[inset_0_1px_0_var(--hairline)]">{footer}</div> : null}
    </aside>
  );
}

export function Chips({ items, onPick, active }: { items: string[]; onPick?: (t: string) => void; active?: string[] }) {
  if (!items.length) return <p className="text-[13px] text-muted">Nothing listed.</p>;
  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map((t) => {
        const look = cn(
          "rounded-[9px] px-2.5 py-1 text-[13px]",
          active?.includes(t) ? "bg-accent-fill text-on-accent" : "bg-fill-2 text-text-2",
        );
        return onPick ? (
          <button
            key={t}
            type="button"
            onClick={() => onPick(t)}
            className={cn(
              look,
              "min-h-7 pointer-coarse:min-h-10",
              !active?.includes(t) && "hover:bg-fill hover:text-text",
            )}
          >
            {t}
          </button>
        ) : (
          <span key={t} className={look}>
            {t}
          </span>
        );
      })}
    </div>
  );
}

export function Line({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 py-1.5 text-[13.5px]">
      <span className="text-muted">{label}</span>
      <span className="text-end">{children}</span>
    </div>
  );
}

export const Heading = ({ children }: { children: ReactNode }) => (
  <h3 className="caps mt-6 mb-2 text-muted">{children}</h3>
);
