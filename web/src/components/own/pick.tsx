/** Choose the thing a link leads to: type a few letters of its name, press it. What is chosen stands above, to take off. */
import { Check, Plus, X } from "lucide-react";
import { useDeferredValue, useId, useState } from "react";
import { Input, Spinner } from "@/components/ui";
import { cn } from "@/lib/cn";
import { bpath, useApi } from "@/lib/queries";

export interface Picked {
  id: string;
  name: string;
}

export function Pick({
  bid,
  kind,
  label,
  many,
  required,
  value,
  onChange,
  error,
}: {
  bid: string;
  kind: string;
  label: string;
  many: boolean;
  required?: boolean;
  value: Picked[];
  onChange: (v: Picked[]) => void;
  error?: string | null;
}) {
  const id = useId();
  const [typed, setTyped] = useState("");
  const words = useDeferredValue(typed.trim());
  const [looking, setLooking] = useState(false);
  const found = useApi<{ items: Picked[] }>(
    looking ? bpath(bid, `/map/find?kind=${encodeURIComponent(kind)}&q=${encodeURIComponent(words)}`) : null,
    { keep: true },
  );
  const items = found.data?.items ?? [];
  const has = (x: Picked) => value.some((v) => v.id === x.id);
  const press = (x: Picked) => {
    if (has(x)) onChange(value.filter((v) => v.id !== x.id));
    else onChange(many ? [...value, x] : [x]);
    if (!many) {
      setLooking(false);
      setTyped("");
    }
  };
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-[13px] font-medium text-foreground/80">
        {required ? label : `${label} (optional)`}
      </label>
      {value.length ? (
        <ul className="flex flex-wrap gap-1.5">
          {value.map((v) => (
            <li
              key={v.id}
              className="inline-flex max-w-full items-center gap-1 rounded-lg bg-accent py-0.5 ps-3 pe-1 text-sm font-medium"
            >
              <span className="min-w-0 truncate">{v.name}</span>
              <button
                type="button"
                aria-label={`Take off ${v.name}`}
                onClick={() => onChange(value.filter((x) => x.id !== v.id))}
                className="grid size-7 shrink-0 place-items-center rounded-md text-foreground/70 hover:bg-muted hover:text-foreground pointer-coarse:size-10"
              >
                <X className="size-3.5" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      {!value.length || many ? (
        <Input
          id={id}
          type="search"
          autoComplete="off"
          placeholder={value.length ? "Add another" : "Find by name"}
          value={typed}
          aria-describedby={error ? `${id}-e` : undefined}
          aria-invalid={error ? true : undefined}
          onFocus={() => setLooking(true)}
          onChange={(e) => {
            setTyped(e.target.value);
            setLooking(true);
          }}
        />
      ) : null}
      {error ? (
        <p id={`${id}-e`} role="alert" className="text-[13px] text-destructive">
          {error}
        </p>
      ) : null}
      {looking && (!value.length || many) ? (
        <div className="rounded-lg bg-muted p-1">
          {found.isLoading ? (
            <Spinner className="m-3" />
          ) : items.length ? (
            <ul aria-label={`${label}: what was found`} className="max-h-56 overflow-y-auto">
              {items.map((x) => (
                <li key={x.id}>
                  <button
                    type="button"
                    aria-pressed={has(x)}
                    onClick={() => press(x)}
                    className={cn(
                      "flex min-h-9 w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-start text-sm hover:bg-accent pointer-coarse:min-h-11",
                      has(x) && "font-medium",
                    )}
                  >
                    {has(x) ? (
                      <Check className="size-4 shrink-0 text-link" aria-hidden />
                    ) : (
                      <Plus className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                    )}
                    <span className="min-w-0 break-words">{x.name}</span>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="px-2.5 py-2 text-[13px] text-muted-foreground">
              {words ? "Nothing by that name." : "There are none yet."}
            </p>
          )}
        </div>
      ) : null}
    </div>
  );
}
