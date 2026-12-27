/** The forms of the first tab: a review typed in by hand, asking a customer, and the link they are sent to. */
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { FormSheet } from "@/components/kit";
import { Button, Field, Input, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { gpath, useAction, useApi } from "@/lib/queries";
import { looksWeb, touched, useSaveSettings, useSettings, webAddress } from "./data";
import { ownRecord } from "./links";
import { Note, Stars, useGo } from "./parts";

const today = () => new Date().toLocaleDateString("en-CA");
/** Suggestions only: any other site can be typed. */
const SITES: [string, string][] = [
  ["google", "Google"],
  ["facebook", "Facebook"],
  ["trustpilot", "Trustpilot"],
  ["other", "Another site"],
];
const BLANK = { site: "google", other: "", rating: 5, text: "", author: "", url: "", day: "" };

export function AddReview({ bid, open, onClose }: { bid: string; open: boolean; onClose: () => void }) {
  const go = useGo();
  const [f, setF] = useState(BLANK);
  useEffect(() => {
    if (open) setF({ ...BLANK, day: today() });
  }, [open]);
  const add = useAction(
    () =>
      api.post<{ id: string; new: boolean }>(gpath(bid, "/reviews"), {
        platform: f.site === "other" ? f.other.trim() : f.site,
        rating: f.rating,
        text: f.text.trim(),
        author: f.author.trim(),
        url: webAddress(f.url),
        reviewed_at: f.day === today() || !f.day ? null : new Date(`${f.day}T12:00:00`).toISOString(),
      }),
    {
      invalidate: touched(bid),
      success: (r) => (r.new ? "Added. We drafted an answer for you." : "You already added this one"),
      onSuccess: (r) => {
        onClose();
        go(ownRecord(bid, r.id));
      },
    },
  );
  const badUrl = f.url.trim() !== "" && !looksWeb(webAddress(f.url));
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Add a review"
      subtitle="Copy it from the site where someone wrote it. We draft an answer, and nothing is posted without your yes."
      submit="Add review"
      pending={add.isPending}
      disabled={badUrl || f.day > today() || (f.site === "other" && f.other.trim().length < 2)}
      onSubmit={() => add.mutate()}
    >
      <Field label="Where was it written">
        {(id) => (
          <Select id={id} value={f.site} onChange={(e) => setF({ ...f, site: e.target.value })}>
            {SITES.map(([k, label]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      {f.site === "other" ? (
        <Field label="Name of the site">
          {(id) => (
            <Input id={id} maxLength={30} value={f.other} onChange={(e) => setF({ ...f, other: e.target.value })} />
          )}
        </Field>
      ) : null}
      <Field label="Stars">
        {(id) => (
          <div className="flex items-center gap-3">
            <Select
              id={id}
              className="max-w-40"
              value={f.rating}
              onChange={(e) => setF({ ...f, rating: Number(e.target.value) })}
            >
              {[5, 4, 3, 2, 1].map((n) => (
                <option key={n} value={n}>
                  {n === 1 ? "1 star" : `${n} stars`}
                </option>
              ))}
            </Select>
            <Stars n={f.rating} />
          </div>
        )}
      </Field>
      <Field label="What they wrote" hint="Leave it empty if they only gave stars.">
        {(id) => (
          <Textarea id={id} maxLength={5000} value={f.text} onChange={(e) => setF({ ...f, text: e.target.value })} />
        )}
      </Field>
      <Field label="Who wrote it" hint="As it shows on the site. The answer greets them by it.">
        {(id) => (
          <Input id={id} maxLength={200} value={f.author} onChange={(e) => setF({ ...f, author: e.target.value })} />
        )}
      </Field>
      <Field label="When">
        {(id) => (
          <Input
            id={id}
            type="date"
            max={today()}
            value={f.day}
            onChange={(e) => setF({ ...f, day: e.target.value })}
          />
        )}
      </Field>
      <Field
        label="Link to the review"
        hint="If you have it. It makes pasting your answer quicker."
        error={badUrl ? "This does not look like a web address." : null}
      >
        {(id) => <Input id={id} maxLength={480} value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} />}
      </Field>
    </FormSheet>
  );
}

interface Person {
  id: string;
  name: string | null;
  email: string | null;
  company: string | null;
}
const nameOf = (p: Person) => p.name || p.email || "No name";

export function AskForReview({ bid, open, onClose }: { bid: string; open: boolean; onClose: () => void }) {
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [who, setWho] = useState<Person | null>(null);
  const [after, setAfter] = useState("");
  const [whyNot, setWhyNot] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    setText("");
    setWho(null);
    setAfter("");
    setWhyNot(null);
  }, [open]);
  useEffect(() => {
    const t = setTimeout(() => setQ(text.trim()), 250);
    return () => clearTimeout(t);
  }, [text]);
  const found = useApi<{ items: Person[] }>(
    open && !who ? gpath(bid, `/contacts?stage=customer&limit=6${q ? `&q=${encodeURIComponent(q)}` : ""}`) : null,
  );
  const ask = useAction(
    () =>
      api.post<{ asked: boolean; why_not?: string | null }>(gpath(bid, "/reviews/ask"), {
        contact_id: who?.id,
        reason: after.trim() || "working with us",
      }),
    {
      invalidate: touched(bid),
      onSuccess: (r) => {
        if (!r.asked) return setWhyNot(r.why_not ?? "This customer can't be asked right now.");
        toast.success("The email is ready and waits for your yes");
        onClose();
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Ask a customer for a review"
      subtitle="We write a short email with the link to your review page. It is sent only after your yes."
      submit="Prepare the email"
      pending={ask.isPending}
      disabled={!who}
      onSubmit={() => ask.mutate()}
    >
      {who ? (
        <Field label="Customer">
          {(id) => (
            <div id={id} className="flex items-center justify-between gap-3 rounded-lg bg-muted px-3 py-2">
              <span className="min-w-0">
                <span className="block truncate text-sm font-medium">{nameOf(who)}</span>
                <span className="block truncate text-[13px] text-muted-foreground">
                  {who.email ?? "No email address"}
                </span>
              </span>
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  setWho(null);
                  setWhyNot(null);
                }}
              >
                Change
              </Button>
            </div>
          )}
        </Field>
      ) : (
        <Field label="Customer">
          {(id) => (
            <div>
              <Input
                id={id}
                autoComplete="off"
                placeholder="Type a name, a business or an email"
                value={text}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") e.preventDefault();
                }}
              />
              <ul className="mt-2 divide-y divide-border overflow-hidden rounded-lg ring-1 ring-border empty:hidden">
                {(found.data?.items ?? []).map((p) => (
                  <li key={p.id}>
                    <button
                      type="button"
                      className="block w-full px-3 py-2 text-start hover:bg-muted focus-visible:bg-muted"
                      onClick={() => setWho(p)}
                    >
                      <span className="block truncate text-sm font-medium">{nameOf(p)}</span>
                      <span className="block truncate text-xs text-muted-foreground">
                        {p.company || p.email || "No email address"}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
              {found.data && !found.data.items.length ? (
                <p className="mt-2 text-[13px] text-muted-foreground">No customer matches that.</p>
              ) : null}
            </div>
          )}
        </Field>
      )}
      <Field
        label="What they just finished"
        hint="For your own list, such as “a wedding order”. You can leave it empty."
      >
        {(id) => <Input id={id} maxLength={60} value={after} onChange={(e) => setAfter(e.target.value)} />}
      </Field>
      {whyNot ? <Note tone="warning">{whyNot}</Note> : null}
    </FormSheet>
  );
}

export function ReviewPage({ bid, open, onClose }: { bid: string; open: boolean; onClose: () => void }) {
  const settings = useSettings(bid);
  const [link, setLink] = useState("");
  const current = settings.data?.review_link ?? "";
  useEffect(() => {
    if (open) setLink(current);
  }, [open, current]);
  const saveIt = useSaveSettings(bid, "Link saved", onClose);
  const bad = link.trim() !== "" && !looksWeb(webAddress(link));
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Your review page"
      subtitle="The page where a customer can write a review. We put this link in the email."
      submit="Save link"
      pending={saveIt.isPending}
      disabled={bad}
      onSubmit={() => saveIt.mutate({ review_link: webAddress(link) })}
    >
      <Field
        label="Link"
        hint="On most review sites it is called “Share” or “Get more reviews”."
        error={bad ? "This does not look like a web address." : null}
      >
        {(id) => <Input id={id} maxLength={480} value={link} onChange={(e) => setLink(e.target.value)} />}
      </Field>
    </FormSheet>
  );
}
