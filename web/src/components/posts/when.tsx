/** The day and time of a post: two quick choices and a box, in the person's own clock. */
import { useState } from "react";
import { Button, Input } from "@/components/ui";
import { forBox } from "./words";

const at = (days: number, hour: number) => {
  const d = new Date();
  d.setDate(d.getDate() + days);
  d.setHours(hour, 0, 0, 0);
  return d;
};
export const tomorrowMorning = () => forBox(at(1, 9));

export function WhenBox({ id, value, onChange }: { id?: string; value: string; onChange: (v: string) => void }) {
  const quick: [string, string][] = [
    ["Tomorrow morning", tomorrowMorning()],
    ["Tomorrow evening", forBox(at(1, 18))],
  ];
  return (
    <div className="space-y-2">
      <Input
        id={id}
        type="datetime-local"
        aria-label={id ? undefined : "Day and time"}
        min={forBox(new Date())}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
      <div className="flex flex-wrap gap-2">
        {quick.map(([label, v]) => (
          <Button key={label} size="sm" type="button" aria-pressed={v === value} onClick={() => onChange(v)}>
            {label}
          </Button>
        ))}
      </div>
    </div>
  );
}

/** Change the time of a post that exists. */
export function ChangeWhen({
  planned,
  saving,
  submit,
  onSave,
  onCancel,
}: {
  planned: string | null;
  saving: boolean;
  submit: string;
  onSave: (iso: string) => void;
  onCancel: () => void;
}) {
  const later = planned && new Date(planned).getTime() > Date.now() ? forBox(new Date(planned)) : tomorrowMorning();
  const [value, setValue] = useState(later);
  const past = !!value && new Date(value).getTime() < Date.now() - 60_000;
  return (
    <form
      className="mt-3 space-y-3 rounded-[14px] bg-surface p-3 ring-1 ring-hairline"
      onSubmit={(e) => {
        e.preventDefault();
        if (value && !past) onSave(new Date(value).toISOString());
      }}
    >
      <WhenBox value={value} onChange={setValue} />
      {past ? <p className="text-[13px] text-critical">That time has passed. Pick a later one.</p> : null}
      <div className="flex justify-end gap-2">
        <Button size="sm" type="button" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button size="sm" type="submit" variant="primary" loading={saving} disabled={!value || past}>
          {submit}
        </Button>
      </div>
    </form>
  );
}
