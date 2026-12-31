/** Small pieces the map editor's forms share. */
import { type ReactNode, useId } from "react";
import { errorMessage } from "@/lib/api";
import { cn } from "@/lib/cn";

export function Wrong({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <p role="alert" className="rounded-lg bg-destructive/10 px-3.5 py-2.5 text-sm text-destructive">
      {typeof error === "string" ? error : errorMessage(error)}
    </p>
  );
}

/** A box to tick, with what it means under it. The whole line can be pressed. */
export function Tick({
  checked,
  onChange,
  label,
  hint,
  disabled,
}: {
  checked: boolean;
  onChange: (on: boolean) => void;
  label: string;
  hint?: string;
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <label className={cn("flex min-h-8 items-start gap-2.5 py-1 text-sm", disabled && "text-muted-foreground")}>
      <input
        type="checkbox"
        className="mt-0.5 size-4 shrink-0 accent-primary pointer-coarse:size-5"
        checked={checked}
        disabled={disabled}
        aria-describedby={hint ? id : undefined}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span className="min-w-0">
        <span className="block font-medium">{label}</span>
        {hint ? (
          <span id={id} className="block text-[13px] text-muted-foreground">
            {hint}
          </span>
        ) : null}
      </span>
    </label>
  );
}

/** The rare choices of a form, out of the way until they are wanted. */
export function More({
  open,
  children,
  label = "More choices",
}: {
  open?: boolean;
  children: ReactNode;
  label?: string;
}) {
  return (
    <details open={open} className="group rounded-xl bg-muted px-3.5">
      <summary className="flex min-h-10 cursor-pointer items-center text-sm font-medium text-foreground/80 select-none">
        {label}
      </summary>
      <div className="space-y-3 pb-3.5">{children}</div>
    </details>
  );
}
