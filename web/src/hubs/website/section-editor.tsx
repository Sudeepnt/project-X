/** One section of a page: its plain name, its boxes by kind, and its place in the order. */
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import { Button, Card, Field, Input, Textarea } from "@/components/ui";
import { count } from "./parts";
import type { Item, SectionData } from "./types";
import { itemLabels, sectionHint, sectionName } from "./words";

export const MAX = {
  pages: 12,
  sections: 20,
  items: 12,
  title: 200,
  text: 6000,
  button: 40,
  itemText: 1500,
  price: 60,
};

/** Up, down and remove: three small buttons with names a screen reader can say. */
export function Order({
  what,
  onUp,
  onDown,
  onRemove,
}: {
  what: string;
  onUp?: () => void;
  onDown?: () => void;
  onRemove?: () => void;
}) {
  return (
    <span className="flex shrink-0 items-center gap-0.5">
      <Button size="sm" variant="ghost" aria-label={`Move ${what} up`} disabled={!onUp} onClick={onUp}>
        <ArrowUp className="size-4" aria-hidden />
      </Button>
      <Button size="sm" variant="ghost" aria-label={`Move ${what} down`} disabled={!onDown} onClick={onDown}>
        <ArrowDown className="size-4" aria-hidden />
      </Button>
      {onRemove ? (
        <Button size="sm" variant="ghost" aria-label={`Remove ${what}`} onClick={onRemove}>
          <Trash2 className="size-4" aria-hidden />
        </Button>
      ) : null}
    </span>
  );
}

/** Move one thing in a list by one place. */
export function moved<T>(list: T[], from: number, by: number): T[] {
  const to = from + by;
  if (to < 0 || to >= list.length) return list;
  const next = [...list];
  const [it] = next.splice(from, 1);
  next.splice(to, 0, it as T);
  return next;
}

export function SectionCard({
  section: s,
  index,
  total,
  onChange,
  onMove,
  onRemove,
}: {
  section: SectionData;
  index: number;
  total: number;
  onChange: (next: SectionData) => void;
  onMove: (by: number) => void;
  onRemove: () => void;
}) {
  const name = sectionName(s.type);
  const labels = itemLabels(s.type);
  const items = s.items ?? [];
  const set = (patch: Partial<SectionData>) => onChange({ ...s, ...patch });
  const setItem = (i: number, patch: Partial<Item>) =>
    set({ items: items.map((it, j) => (j === i ? { ...it, ...patch } : it)) });
  const known = ["hero", "features", "services", "text", "proof", "faq", "contact"].includes(s.type);
  return (
    <Card className="p-4 sm:p-5">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-sm font-semibold">{name}</h3>
          <p className="text-xs text-muted-foreground">
            {known ? sectionHint(s.type) : "A newer kind of section. Its heading and text can be changed here."}
          </p>
        </div>
        <Order
          what={`the section ${name}`}
          onUp={index > 0 ? () => onMove(-1) : undefined}
          onDown={index < total - 1 ? () => onMove(1) : undefined}
          onRemove={onRemove}
        />
      </div>
      <div className="space-y-3">
        <Field label={s.type === "hero" ? "Headline" : "Heading"}>
          {(id) => (
            <Input
              id={id}
              maxLength={MAX.title}
              value={s.title ?? ""}
              onChange={(e) => set({ title: e.target.value })}
            />
          )}
        </Field>
        {!labels ? (
          <Field
            label={s.type === "hero" ? "Line under the headline" : "Text"}
            hint={
              s.type === "text"
                ? `Leave an empty line to start a new paragraph. ${count((s.text ?? "").length, MAX.text)}`
                : undefined
            }
          >
            {(id) => (
              <Textarea
                id={id}
                rows={s.type === "text" ? 7 : 2}
                maxLength={MAX.text}
                value={s.text ?? ""}
                onChange={(e) => set({ text: e.target.value })}
              />
            )}
          </Field>
        ) : null}
        {s.type === "hero" ? (
          <Field
            label="Words on the button"
            hint="The button always leads to your contact page. Leave empty for no button."
          >
            {(id) => (
              <Input
                id={id}
                maxLength={MAX.button}
                value={s.button ?? ""}
                onChange={(e) => set({ button: e.target.value })}
              />
            )}
          </Field>
        ) : null}

        {labels ? (
          <div className="space-y-2.5">
            {items.map((it, i) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: cards have no id; the boxes are controlled
              <div key={i} className="rounded-xl bg-muted p-3">
                <div className="flex items-start gap-2">
                  <div className="grid min-w-0 flex-1 gap-2 sm:grid-cols-2">
                    <Field label={labels.title} error={it.title.trim() ? null : "Needed"}>
                      {(id) => (
                        <Input
                          id={id}
                          maxLength={MAX.title}
                          value={it.title}
                          onChange={(e) => setItem(i, { title: e.target.value })}
                        />
                      )}
                    </Field>
                    {labels.price ? (
                      <Field label={labels.price}>
                        {(id) => (
                          <Input
                            id={id}
                            maxLength={MAX.price}
                            value={it.price ?? ""}
                            onChange={(e) => setItem(i, { price: e.target.value })}
                          />
                        )}
                      </Field>
                    ) : null}
                    <Field label={labels.text} className={labels.price ? "sm:col-span-2" : undefined}>
                      {(id) => (
                        <Textarea
                          id={id}
                          rows={labels.price ? 2 : 1}
                          maxLength={MAX.itemText}
                          value={it.text ?? ""}
                          onChange={(e) => setItem(i, { text: e.target.value })}
                        />
                      )}
                    </Field>
                  </div>
                  <Order
                    what={`card ${i + 1}`}
                    onUp={i > 0 ? () => set({ items: moved(items, i, -1) }) : undefined}
                    onDown={i < items.length - 1 ? () => set({ items: moved(items, i, 1) }) : undefined}
                    onRemove={() => set({ items: items.filter((_, j) => j !== i) })}
                  />
                </div>
              </div>
            ))}
            <div className="flex flex-wrap items-center gap-3">
              <Button
                size="sm"
                icon={<Plus className="size-3.5" aria-hidden />}
                disabled={items.length >= MAX.items}
                onClick={() => set({ items: [...items, { title: "", text: "", price: "" }] })}
              >
                {labels.add}
              </Button>
              <span className="text-xs text-muted-foreground">{count(items.length, MAX.items)}</span>
            </div>
          </div>
        ) : null}
      </div>
    </Card>
  );
}
