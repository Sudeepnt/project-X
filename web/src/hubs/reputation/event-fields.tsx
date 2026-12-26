/** The boxes for an event, shared by planning one and changing one. */
import { Field, Input, Segmented } from "@/components/ui";

export interface EventDraft {
  title: string;
  kind: string;
  at: string;
  where: string;
  seats: string;
}
export const emptyEvent: EventDraft = { title: "", kind: "webinar", at: "", where: "", seats: "" };

const two = (n: number) => String(n).padStart(2, "0");
/** An instant as the date-and-time box wants it, in the reader's own time. */
export const forBox = (iso: string): string => {
  const d = new Date(iso);
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`;
};
export const instant = (box: string): string => new Date(box).toISOString();

/** The end of the sign-up address: readable, and different for the same event on another day. */
export function slugOf(title: string, at: string): string {
  const words = title
    .normalize("NFKD")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 50);
  const day = at.slice(0, 16).replace(/[^0-9]/g, "");
  return `${words || "event"}-${day}`.replace(/-+/g, "-");
}

export function eventProblem(f: EventDraft, wasAt?: string): string | null {
  if (f.title.trim().length < 3) return "Give it a name";
  if (!f.at || Number.isNaN(new Date(f.at).getTime())) return "Pick a day and a time";
  if (f.at !== wasAt && new Date(f.at).getTime() < Date.now()) return "Pick a time that is still to come";
  if (f.seats && !(Number.isInteger(Number(f.seats)) && Number(f.seats) >= 1)) return "Places must be a whole number";
  return null;
}

export function EventFields({
  value: f,
  onChange,
  fixedKind,
  wasAt,
}: {
  value: EventDraft;
  onChange: (f: EventDraft) => void;
  fixedKind?: boolean;
  wasAt?: string;
}) {
  const online = f.kind !== "in_person";
  const past = !!f.at && f.at !== wasAt && new Date(f.at).getTime() < Date.now();
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone.replace(/_/g, " ");
  return (
    <>
      {fixedKind ? null : (
        <Segmented
          value={f.kind}
          onChange={(kind) => onChange({ ...f, kind })}
          options={[
            { value: "webinar", label: "Online" },
            { value: "in_person", label: "In person" },
          ]}
        />
      )}
      <Field label="Name">
        {(id) => (
          <Input id={id} maxLength={200} value={f.title} onChange={(e) => onChange({ ...f, title: e.target.value })} />
        )}
      </Field>
      <Field
        label="Starts"
        hint={`In your own time (${zone}).`}
        error={past ? "Pick a time that is still to come." : null}
      >
        {(id) => (
          <Input id={id} type="datetime-local" value={f.at} onChange={(e) => onChange({ ...f, at: e.target.value })} />
        )}
      </Field>
      <Field
        label={online ? "Link to join" : "Address"}
        hint={
          online
            ? "Only people who signed up get it, by email. You can add it later."
            : "Shown on the sign-up page and in the email."
        }
      >
        {(id) => (
          <Input id={id} maxLength={480} value={f.where} onChange={(e) => onChange({ ...f, where: e.target.value })} />
        )}
      </Field>
      <Field label="Places" hint="Sign-up closes when they are taken. Leave it empty for no limit.">
        {(id) => (
          <Input
            id={id}
            inputMode="numeric"
            className="max-w-32"
            value={f.seats}
            onChange={(e) => onChange({ ...f, seats: e.target.value.replace(/\D/g, "").slice(0, 6) })}
          />
        )}
      </Field>
    </>
  );
}
