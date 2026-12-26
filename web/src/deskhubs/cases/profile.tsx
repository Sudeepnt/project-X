/** Joining as a licensed professional, and keeping those details right. Our staff check the licence. */
import { useMemo, useState } from "react";
import { Section } from "@/components/kit";
import { Button, Field, Input, Select } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { useAction } from "@/lib/queries";
import { countries } from "@/lib/world";
import type { Profile } from "./types";
import { KINDS, kindWord } from "./words";

const HOURS: [number, string][] = [
  [4, "4 hours"],
  [12, "12 hours"],
  [24, "1 day"],
  [48, "2 days"],
  [72, "3 days"],
  [120, "5 days"],
  [240, "10 days"],
];

export function ProfileForm({ profile }: { profile: Profile | null }) {
  const [f, setF] = useState({
    name: profile?.name ?? "",
    kind: profile?.kind ?? "accounting",
    licence_no: profile?.licence_no ?? "",
    country: profile?.country ?? "",
    response_hours: profile?.response_hours ?? 48,
  });
  const save = useAction(
    () => api.put<Profile>("/api/v1/desk/profile", { ...f, name: f.name.trim(), licence_no: f.licence_no.trim() }),
    {
      invalidate: ["/api/v1/desk/profile"],
      success: (p) => (p.status === "verified" ? "Saved" : "Sent. We check your licence, then cases show up here."),
    },
  );
  const code = f.country.trim().toUpperCase();
  const places = useMemo(() => countries(), []);
  const okCountry = /^[A-Z]{2}$/.test(code);
  const checkedAgain =
    profile?.status === "verified" &&
    (f.licence_no.trim() !== profile.licence_no || f.kind !== profile.kind || code !== profile.country);
  const known = HOURS.some(([h]) => h === f.response_hours);
  const submit = async () => {
    if (checkedAgain) {
      const sure = await ask({
        title: "Have your licence checked again?",
        body: "A new licence, kind of work or country is checked by us first. You see no cases until then.",
        confirmLabel: "Save and have it checked",
      });
      if (!sure) return;
    }
    save.mutate();
  };
  return (
    <Section
      title={profile ? "Your details" : "Join as a professional"}
      subtitle={
        profile
          ? "Businesses see your name, your kind of work and, on what you sign, your licence number."
          : "Accountants, lawyers and other licensed people take cases from the businesses here. We check your licence first."
      }
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Your name, as on your licence">
            {(id) => (
              <Input
                id={id}
                required
                minLength={2}
                maxLength={200}
                value={f.name}
                onChange={(e) => setF({ ...f, name: e.target.value })}
              />
            )}
          </Field>
          <Field label="Your work">
            {(id) => (
              <Select id={id} value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
                {KINDS.some(([k]) => k === f.kind) ? null : <option value={f.kind}>{kindWord(f.kind)}</option>}
                {KINDS.map(([k, label]) => (
                  <option key={k} value={k}>
                    {label}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Licence number">
            {(id) => (
              <Input
                id={id}
                required
                minLength={2}
                maxLength={100}
                autoComplete="off"
                value={f.licence_no}
                onChange={(e) => setF({ ...f, licence_no: e.target.value })}
              />
            )}
          </Field>
          <Field label="Country that gave it">
            {(id) => (
              <Select id={id} required value={code} onChange={(e) => setF({ ...f, country: e.target.value })}>
                <option value="">Choose</option>
                {places.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="You answer within" hint="Miss it and the case goes to someone else.">
            {(id) => (
              <Select
                id={id}
                value={f.response_hours}
                onChange={(e) => setF({ ...f, response_hours: Number(e.target.value) })}
              >
                {known ? null : <option value={f.response_hours}>{f.response_hours} hours</option>}
                {HOURS.map(([h, label]) => (
                  <option key={h} value={h}>
                    {label}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        <Button
          type="submit"
          variant="primary"
          loading={save.isPending}
          disabled={f.name.trim().length < 2 || f.licence_no.trim().length < 2 || !okCountry}
        >
          {profile ? "Save" : "Send for checking"}
        </Button>
      </form>
    </Section>
  );
}
