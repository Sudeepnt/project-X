/** People who send you customers for a share, people to keep warm, and the fact sheet you hand to either. */
import { HandCoins, Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { FormSheet, Loaded, LoadedList, Section } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input, Select, Sheet } from "@/components/ui";
import { api } from "@/lib/api";
import { formatMoney, formatNumber } from "@/lib/format";
import { useAction, useApi, useList } from "@/lib/queries";
import { spath, touched } from "./data";
import { FactSheetCard } from "./fact-sheet";
import { KeepInTouchCard } from "./keep-in-touch";
import { ownRecord } from "./links";
import { Go, Note, PersonPicker, personName } from "./parts";
import type { Overview, Partner, Person } from "./types";
import { PARTNER_KINDS, partnerKind, share, toShare } from "./words";

export function PartnersTab({ bid }: { bid: string; info: Overview }) {
  return (
    <>
      <PartnersCard bid={bid} />
      <KeepInTouchCard bid={bid} />
      <FactSheetCard bid={bid} />
    </>
  );
}

const sent = (n: number) => (n === 1 ? "1 person sent" : `${formatNumber(n)} people sent`);
const dealsWon = (n: number) => (n === 1 ? "1 deal won" : `${formatNumber(n)} deals won`);

function PartnersCard({ bid }: { bid: string }) {
  const list = useApi<{ items: Partner[] }>(spath(bid, "/partners"));
  const [editing, setEditing] = useState<Partner | "new" | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const opened = list.data?.items.find((p) => p.id === open);
  return (
    <Section
      title="Partners who send you customers"
      subtitle="When a deal with somebody they sent is won, their share becomes a bill that waits for your yes."
      action={
        <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setEditing("new")}>
          Add a partner
        </Button>
      }
      flush
    >
      <Loaded query={list} rows={2}>
        {({ items }) =>
          items.length ? (
            <ul className="divide-y divide-border border-t border-border">
              {items.map((p) => (
                <li key={p.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 py-3">
                  <div className="min-w-0 flex-1 basis-60">
                    <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                      {p.name}
                      {p.status === "paused" ? <Badge>Paused</Badge> : null}
                    </p>
                    <p className="text-[13px] text-foreground/80">
                      {[partnerKind(p.kind), `${share(p.commission_bp)} of each won deal`].join(" · ")}
                    </p>
                    <p className="text-[13px] text-muted-foreground">
                      {[
                        sent(p.leads),
                        dealsWon(p.won_deals),
                        `${formatMoney(p.commission_minor, p.currency)} earned so far`,
                      ].join(" · ")}
                    </p>
                  </div>
                  <div className="flex gap-1.5">
                    <Button size="sm" variant="ghost" onClick={() => setEditing(p)}>
                      Change
                    </Button>
                    <Button size="sm" onClick={() => setOpen(p.id)}>
                      People they sent
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState
              icon={<HandCoins className="size-5" aria-hidden />}
              title="No partners yet"
              body="Add someone who sends you customers. You say who they sent, and their share is worked out when a deal is won."
              action={
                <Button variant="primary" onClick={() => setEditing("new")}>
                  Add a partner
                </Button>
              }
            />
          )
        }
      </Loaded>
      <PartnerForm bid={bid} partner={editing} onClose={() => setEditing(null)} />
      {opened ? <PeopleSent bid={bid} p={opened} onClose={() => setOpen(null)} /> : null}
    </Section>
  );
}

function PartnerForm({ bid, partner, onClose }: { bid: string; partner: Partner | "new" | null; onClose: () => void }) {
  const known = partner && partner !== "new" ? partner : null;
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [kind, setKind] = useState("referral");
  const [pct, setPct] = useState("10");
  const [status, setStatus] = useState("active");
  // biome-ignore lint/correctness/useExhaustiveDependencies: fill the form once, when the sheet opens
  useEffect(() => {
    if (!partner) return;
    setName(known?.name ?? "");
    setEmail(known?.email ?? "");
    setKind(known?.kind ?? "referral");
    setPct(known ? String(known.commission_bp / 100) : "10");
    setStatus(known?.status ?? "active");
  }, [partner]);
  const bp = toShare(pct, 50);
  const body = { name: name.trim(), email: email.trim(), commission_bp: bp };
  const save = useAction(
    () =>
      known
        ? api.patch(spath(bid, `/partners/${known.id}`), { ...body, status })
        : api.post(spath(bid, "/partners"), { ...body, kind }),
    { invalidate: touched(bid), success: known ? "Partner changed" : "Partner added", onSuccess: onClose },
  );
  return (
    <FormSheet
      open={!!partner}
      onClose={onClose}
      title={known ? "Change this partner" : "Add a partner"}
      submit={known ? "Save changes" : "Add the partner"}
      pending={save.isPending}
      disabled={name.trim().length < 2 || !/^\S+@\S+\.\S+$/.test(email.trim()) || bp === null}
      onSubmit={() => save.mutate()}
    >
      <Field label="Name">
        {(id) => <Input id={id} maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />}
      </Field>
      <Field label="Email">
        {(id) => (
          <Input id={id} type="email" maxLength={320} value={email} onChange={(e) => setEmail(e.target.value)} />
        )}
      </Field>
      {known ? (
        <Field label="Working together" hint="A paused partner earns nothing on deals won from now on.">
          {(id) => (
            <Select id={id} value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="active">Yes</option>
              <option value="paused">Paused</option>
            </Select>
          )}
        </Field>
      ) : (
        <Field label="What they do">
          {(id) => (
            <Select id={id} value={kind} onChange={(e) => setKind(e.target.value)}>
              {PARTNER_KINDS.map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </Select>
          )}
        </Field>
      )}
      <Field
        label="Their share of each won deal, in %"
        hint={known ? "Used for deals won from now on. What was worked out before stays." : null}
        error={bp === null ? "A number from 0 to 50." : null}
      >
        {(id) => (
          <Input
            id={id}
            inputMode="decimal"
            className="w-28 tabular"
            value={pct}
            onChange={(e) => setPct(e.target.value.replace(/[^\d.]/g, "").slice(0, 5))}
          />
        )}
      </Field>
    </FormSheet>
  );
}

/** Who a partner sent, and saying that they sent someone. */
function PeopleSent({ bid, p, onClose }: { bid: string; p: Partner; onClose: () => void }) {
  const list = useList<Person>(spath(bid, `/partners/${p.id}/people?limit=20`));
  const [who, setWho] = useState<Person | null>(null);
  const add = useAction((id: string) => api.post(spath(bid, `/partners/${p.id}/people/${id}`)), {
    invalidate: touched(bid),
    success: "Saved",
    onSuccess: () => setWho(null),
  });
  return (
    <Sheet open onOpenChange={(o) => !o && onClose()} title={`People ${p.name} sent`}>
      <div className="space-y-5">
        <LoadedList list={list} rows={2}>
          {(rows) =>
            rows.length ? (
              <div className="overflow-hidden rounded-xl ring-1 ring-border">
                <ul className="divide-y divide-border">
                  {rows.map((c) => (
                    <li key={c.id} className="px-4 py-3 text-sm">
                      <Go to={ownRecord(bid, c.id)}>{personName(c)}</Go>
                      {c.company && c.name ? (
                        <span className="block text-[13px] text-muted-foreground">{c.name}</span>
                      ) : null}
                    </li>
                  ))}
                </ul>
                {list.hasMore ? (
                  <div className="border-t border-border p-2 text-center">
                    <Button size="sm" variant="ghost" loading={list.loadingMore} onClick={list.more}>
                      Show more
                    </Button>
                  </div>
                ) : null}
              </div>
            ) : (
              <Note>Nobody yet. Add each person they send you, before the deal is won.</Note>
            )
          }
        </LoadedList>
        {p.status === "paused" ? null : (
          <div className="space-y-3">
            <PersonPicker
              bid={bid}
              value={who}
              onChange={setWho}
              label="Add someone they sent"
              hint="Only deals won after this count."
            />
            <Button variant="primary" disabled={!who} loading={add.isPending} onClick={() => who && add.mutate(who.id)}>
              They sent this person
            </Button>
          </div>
        )}
      </div>
    </Sheet>
  );
}
