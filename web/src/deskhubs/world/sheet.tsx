/** Add something we heard about, or correct what was found before it goes to the clients it touches. */
import { X } from "lucide-react";
import { useEffect, useState } from "react";
import { FormSheet } from "@/components/kit";
import { Button, Field, Input, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction } from "@/lib/queries";
import { type Item, KINDS, WORLD, type WorkKind } from "./types";

interface Read {
  url: string;
  title: string;
  summary: string;
  kind: string;
  work: string[];
  price_text: string;
}

export type Open = { add: true } | { item: Item } | null;

export function ItemSheet({ open, kinds, onClose }: { open: Open; kinds: WorkKind[]; onClose: () => void }) {
  const item = open && "item" in open ? open.item : null;
  const [url, setUrl] = useState("");
  const [title, setTitle] = useState("");
  const [summary, setSummary] = useState("");
  const [kind, setKind] = useState("release");
  const [work, setWork] = useState<string[]>([]);
  const [price, setPrice] = useState("");
  const [countries, setCountries] = useState("");
  const [note, setNote] = useState("");
  const [on, setOn] = useState("");
  // biome-ignore lint/correctness/useExhaustiveDependencies: filled in once for each one that is opened
  useEffect(() => {
    setUrl(item?.url ?? "");
    setTitle(item?.title ?? "");
    setSummary(item?.summary ?? "");
    setKind(item?.kind ?? "release");
    setWork(item?.work.map((w) => w.key) ?? []);
    setPrice(item?.price_text ?? "");
    setCountries(item?.countries.join(", ") ?? "");
    setNote(item?.note ?? "");
    setOn("");
  }, [item?.id, !open]);

  const read = useAction(() => api.post<Read>(`${WORLD}/read`, { url }), {
    onSuccess: (r) => {
      setUrl(r.url);
      if (r.title) setTitle(r.title);
      if (r.summary) setSummary(r.summary);
      setKind(r.kind);
      setWork(r.work);
      setPrice(r.price_text);
    },
  });
  const codes = countries
    .split(/[\s,]+/)
    .map((c) => c.trim().toUpperCase())
    .filter(Boolean);
  const badCountry = codes.some((c) => !/^[A-Z]{2}$/.test(c));
  const body = { title, summary, kind, work, price_text: price, countries: codes, note };
  const save = useAction(
    () =>
      item
        ? api.post(`${WORLD}/items/${item.id}/check`, body)
        : api.post(`${WORLD}/items`, { ...body, url, published_on: on || null }),
    { invalidate: [WORLD], success: "Every client it touches is told", onSuccess: onClose },
  );
  const name = (key: string) => kinds.find((k) => k.key === key)?.name ?? key;
  return (
    <FormSheet
      open={!!open}
      onClose={onClose}
      title={item ? "Check it" : "Add something you heard about"}
      subtitle="Every client who sells this kind of work reads the same words. Never name a client in them."
      submit={item ? "It is right, tell them" : "Add it and tell them"}
      pending={save.isPending}
      disabled={title.trim().length < 4 || !work.length || badCountry || (!item && !url.trim())}
      onSubmit={() => save.mutate()}
    >
      {item ? null : (
        <Field label="Its page" hint="Paste the address, then let us read it and correct what is wrong.">
          {(id) => (
            <div className="flex gap-2">
              <Input
                id={id}
                value={url}
                inputMode="url"
                placeholder="https://"
                onChange={(e) => setUrl(e.target.value)}
              />
              <Button loading={read.isPending} disabled={url.trim().length < 4} onClick={() => read.mutate()}>
                Read it
              </Button>
            </div>
          )}
        </Field>
      )}
      <Field label="Title">
        {(id) => <Input id={id} value={title} maxLength={300} onChange={(e) => setTitle(e.target.value)} />}
      </Field>
      <Field label="What it is">
        {(id) => (
          <Select id={id} value={kind} onChange={(e) => setKind(e.target.value)}>
            {KINDS.map((k) => (
              <option key={k.value} value={k.value}>
                {k.label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Which work it does" hint="Clients who sell one of these are told. Up to five.">
        {(id) => (
          <div className="space-y-2">
            {work.length ? (
              <ul className="flex flex-wrap gap-1.5">
                {work.map((w) => (
                  <li key={w}>
                    <button
                      type="button"
                      className="inline-flex min-h-7 items-center gap-1 rounded-full bg-accent px-2.5 text-[13px] hover:brightness-95"
                      onClick={() => setWork(work.filter((x) => x !== w))}
                      aria-label={`Take ${name(w)} off`}
                    >
                      {name(w)} <X className="size-3.5" aria-hidden />
                    </button>
                  </li>
                ))}
              </ul>
            ) : null}
            <Select
              id={id}
              value=""
              disabled={work.length >= 5}
              onChange={(e) => e.target.value && setWork([...work, e.target.value])}
            >
              <option value="">{work.length ? "Add another" : "Choose one"}</option>
              {kinds
                .filter((k) => !work.includes(k.key))
                .map((k) => (
                  <option key={k.key} value={k.key}>
                    {k.name}
                  </option>
                ))}
            </Select>
          </div>
        )}
      </Field>
      <Field label="What it says about itself">
        {(id) => (
          <Textarea id={id} rows={3} value={summary} maxLength={1000} onChange={(e) => setSummary(e.target.value)} />
        )}
      </Field>
      <Field label="Its price, as they write it" hint="Leave it empty when you don't know.">
        {(id) => (
          <Input
            id={id}
            value={price}
            maxLength={60}
            placeholder="$20 a month"
            onChange={(e) => setPrice(e.target.value)}
          />
        )}
      </Field>
      <Field label="What we think of it" hint="Clients read this under “Our team says”.">
        {(id) => (
          <Textarea
            id={id}
            rows={3}
            value={note}
            maxLength={600}
            placeholder="We tried it: fine for a small shop, not for payroll."
            onChange={(e) => setNote(e.target.value)}
          />
        )}
      </Field>
      <details className="text-sm">
        <summary className="cursor-pointer text-[13px] font-medium text-link">More choices</summary>
        <div className="mt-3 space-y-4">
          <Field
            label="Only for these countries"
            hint="Two letters each, like IN, US. Empty means everywhere."
            error={badCountry ? "Write each country as two letters, like IN or US." : null}
          >
            {(id) => <Input id={id} value={countries} onChange={(e) => setCountries(e.target.value)} />}
          </Field>
          {item ? null : (
            <Field label="The day it came out">
              {(id) => <Input id={id} type="date" value={on} onChange={(e) => setOn(e.target.value)} />}
            </Field>
          )}
        </div>
      </details>
    </FormSheet>
  );
}
