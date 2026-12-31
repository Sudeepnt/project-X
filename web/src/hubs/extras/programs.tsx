/** Your own programs: keys that let a program read the business, and ask for things the way a person here does. */
import { KeyRound, Plus } from "lucide-react";
import { useState } from "react";
import { DataTable, Loaded, Section } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input, Select, Sheet } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate, timeAgo } from "@/lib/format";
import { bpath, useAction, useApi, useMe } from "@/lib/queries";
import { CopyButton, Notice, Reach } from "./parts";

interface ProgramKey {
  id: string;
  name: string;
  ending: string;
  can: "read" | "ask";
  made_by: string | null;
  made_at: string;
  expires_at: string;
  last_used_at: string | null;
  status: "working" | "ran_out" | "taken_back";
}
interface Keys {
  items: ProgramKey[];
  address: string;
  ontology: string;
  days: number[];
}

const CAN = { read: "Only read", ask: "Read, and ask for things" };
const STATUS = {
  working: <Badge tone="good">Working</Badge>,
  ran_out: <Badge>Ran out</Badge>,
  taken_back: <Badge>Taken back</Badge>,
};
const DAY = { day: "numeric", month: "short", year: "numeric" } as const;
const howLong = (days: number) => (days === 365 ? "One year" : days === 7 ? "One week" : `${days} days`);

export function ProgramsTab({ bid }: { bid: string }) {
  const me = useMe();
  const role = me.data?.businesses.find((b) => b.id === bid)?.role;
  if (!me.data) return null;
  if (role !== "owner" && role !== "admin")
    return (
      <EmptyState
        icon={<KeyRound className="size-5" aria-hidden />}
        title="Keys are for the owner and admins"
        body="A key lets a program outside this place read the business. Ask the owner if you need one."
      />
    );
  return <Programs bid={bid} />;
}

function Programs({ bid }: { bid: string }) {
  const keys = useApi<Keys>(bpath(bid, "/sdk-keys"));
  const [making, setMaking] = useState(false);
  const takeBack = useAction((id: string) => api.post(bpath(bid, `/sdk-keys/${id}/take-back`)), {
    invalidate: [bpath(bid, "/sdk-keys")],
    success: "The key no longer works",
  });
  const back = async (k: ProgramKey) => {
    const sure = await ask({
      title: `Take back the key for ${k.name}?`,
      body: "The program that uses it stops at once. This can't be undone, but you can make a new key.",
      confirmLabel: "Take it back",
    });
    if (sure) takeBack.mutate(k.id);
  };
  return (
    <Loaded query={keys} rows={4}>
      {(d) => (
        <>
          <Section
            title="Let a program read your business"
            subtitle="A developer can write a program for you that reads your clients, jobs and invoices, and asks for things to be done. It gets in with a key."
            action={
              <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setMaking(true)}>
                Make a key
              </Button>
            }
          >
            <dl className="space-y-3 text-sm">
              {[
                { label: "The address your developer needs", value: d.address, copy: "Copy the address" },
                { label: "The name of your business in the program", value: d.ontology, copy: "Copy the name" },
              ].map(({ label, value, copy }) => (
                <div key={label} className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
                  <dt className="w-full text-[13px] text-muted-foreground">{label}</dt>
                  <dd className="min-w-0 font-medium break-all">{value}</dd>
                  <CopyButton text={value} label={copy} done="Copied" />
                </div>
              ))}
            </dl>
            <p className="mt-4 text-[13px] text-muted-foreground">
              It speaks the language of the open-source Ontology SDK for TypeScript. Your developer can start from
              there.
            </p>
          </Section>
          <Section title="Your keys" flush>
            <DataTable
              label="Keys"
              rows={d.items}
              rowKey={(k) => k.id}
              under={(k) =>
                k.status === "working" ? (
                  <Button size="sm" loading={takeBack.isPending && takeBack.variables === k.id} onClick={() => back(k)}>
                    Take it back<span className="sr-only">: {k.name}</span>
                  </Button>
                ) : null
              }
              empty={
                <EmptyState
                  title="No keys yet"
                  body="Nothing outside this place can read your business. That is how it stays until you make a key."
                />
              }
              columns={[
                {
                  header: "What it is for",
                  cell: (k) => (
                    <span>
                      <span className="font-medium">{k.name}</span>
                      <span className="block text-[13px] text-muted-foreground">Ends in {k.ending}</span>
                    </span>
                  ),
                },
                { header: "May", cell: (k) => CAN[k.can] },
                { header: "Made by", cell: (k) => k.made_by ?? "Someone who left", wide: true },
                { header: "Last used", cell: (k) => (k.last_used_at ? timeAgo(k.last_used_at) : "Not yet") },
                { header: "Works until", cell: (k) => formatDate(k.expires_at, DAY) },
                { header: "Now", cell: (k) => STATUS[k.status] },
              ]}
            />
          </Section>
          {making ? <MakeSheet bid={bid} days={d.days} onClose={() => setMaking(false)} /> : null}
        </>
      )}
    </Loaded>
  );
}

function MakeSheet({ bid, days, onClose }: { bid: string; days: number[]; onClose: () => void }) {
  const [name, setName] = useState("");
  const [can, setCan] = useState<"read" | "ask">("read");
  const [lasts, setLasts] = useState(90);
  const make = useAction(() => api.post<{ key: string }>(bpath(bid, "/sdk-keys"), { name, can, days: lasts }), {
    invalidate: [bpath(bid, "/sdk-keys")],
  });
  const key = make.data?.key;
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={key ? "Your new key" : "Make a key"}
      subtitle={key ? name : "For one program. Make another for the next one, so you can stop each by itself."}
    >
      {key ? (
        <div className="space-y-4">
          <Notice tone="warning">
            Copy it now. It is shown this once and can't be read back, by you or by us. If it gets lost, take it back
            and make another.
          </Notice>
          <p className="rounded-xl bg-muted p-4 font-mono text-[13px] break-all select-all">{key}</p>
          <div className="flex flex-wrap gap-2">
            <CopyButton text={key} label="Copy the key" done="Key copied" />
            <Button variant="primary" size="sm" onClick={onClose}>
              I have it
            </Button>
          </div>
          <p className="text-sm text-foreground/80">
            Whoever has it can read your business, so send it the way you would send a password.
          </p>
        </div>
      ) : (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            make.mutate();
          }}
        >
          <Field label="What is it for?">
            {(id) => (
              <Input
                id={id}
                required
                maxLength={80}
                placeholder="The monthly report"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            )}
          </Field>
          <Field label="What may it do?">
            {(id) => (
              <Select id={id} value={can} onChange={(e) => setCan(e.target.value as "read" | "ask")}>
                <option value="read">{CAN.read}</option>
                <option value="ask">{CAN.ask}</option>
              </Select>
            )}
          </Field>
          <Field label="How long does it work?">
            {(id) => (
              <Select id={id} value={String(lasts)} onChange={(e) => setLasts(Number(e.target.value))}>
                {days.map((n) => (
                  <option key={n} value={n}>
                    {howLong(n)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Reach
            sees={["Your clients, jobs, invoices, posts and the other records of the departments you can open"]}
            does={
              can === "read"
                ? ["Read, count and add up", "Use the tools in the toolbox"]
                : [
                    "Read, count and add up",
                    "Use the tools in the toolbox",
                    "Ask for things, like sending an invoice. It becomes a card here, by the same rules as everything else",
                  ]
            }
            never="It never sees what people are paid or staff records, and it can never say yes to a card."
          />
          <Button type="submit" variant="primary" disabled={!name.trim()} loading={make.isPending}>
            Make the key
          </Button>
        </form>
      )}
    </Sheet>
  );
}
