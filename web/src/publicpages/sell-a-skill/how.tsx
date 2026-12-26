/** What a skill can and can't do, the full list of what it may refer to, and how a partner's own system reports back. */
import { Download } from "lucide-react";
import { useState } from "react";
import { DataTable, Loaded, Section } from "@/components/kit";
import { Button, Input, Segmented } from "@/components/ui";
import { useApi } from "@/lib/queries";
import type { Kit } from "./types";
import { area, MARKET, plain, spaced } from "./words";

export function HowTab() {
  const kit = useApi<Kit>(`${MARKET}/kit`);
  return (
    <div>
      <Section title="What a skill is">
        <div className="space-y-2 text-[14px]">
          <p>
            A skill waits for something to happen in a business, such as a new support question, and then suggests one
            action the product already knows how to do. The owner's own rules decide whether it needs their yes.
          </p>
          <p>
            It reads only the few details that come with what happened. It never sees the business's records, and it
            can't carry program code.
          </p>
          <p>
            A skill for one country can also put the dates of its returns and payments in the calendar. It names the
            kind of expert who can take over.
          </p>
        </div>
      </Section>
      <Section title="If you have a system of your own" subtitle="Optional. It can tell a business how work is going.">
        <div className="space-y-2 text-[14px]">
          <p>
            When a business adds your skill, its owner gets an address and a secret once, to pass on to you. Your system
            posts a short message to that address:
          </p>
          <pre className="overflow-x-auto rounded-[12px] bg-fill-2 px-4 py-3 font-mono text-[12.5px]">
            {'{"kind": "filing", "ref": "2026-12", "status": "accepted", "data": {}}'}
          </pre>
          <p>
            Sign the exact text you post with the secret (HMAC-SHA256, written in hex) and put the result in a header
            named <span className="font-mono text-[13px]">X-Signature</span>. A message without the right signature is
            refused. The largest one is 64 KB.
          </p>
        </div>
      </Section>
      <Loaded query={kit}>{(k) => <Reference kit={k} />}</Loaded>
    </div>
  );
}

function Reference({ kit }: { kit: Kit }) {
  const [what, setWhat] = useState<"events" | "actions">("events");
  const [find, setFind] = useState("");
  const [max, setMax] = useState(20);
  const department = (key: string) => kit.departments.find((d) => d.key === area(key))?.title ?? "The whole product";
  const all =
    what === "events"
      ? Object.entries(kit.events).map(([key, e]) => ({
          key,
          title: plain(e.description),
          more: e.fields.map(spaced).join(", ") || "No details",
        }))
      : Object.entries(kit.actions).map(([key, a]) => ({ key, title: a.title, more: department(a.module) }));
  const q = find.trim().toLowerCase();
  const rows = q ? all.filter((r) => `${r.key} ${r.title} ${r.more}`.toLowerCase().includes(q)) : all;
  const save = () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(kit, null, 2)], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "skill-reference.json";
    a.click();
    URL.revokeObjectURL(url);
  };
  return (
    <Section
      title="What a skill can refer to"
      subtitle="Everything it can wait for, and everything it can suggest."
      action={
        <Button size="sm" icon={<Download className="size-4" aria-hidden />} onClick={save}>
          Download it all
        </Button>
      }
      flush
    >
      <div className="flex flex-wrap items-center gap-3 px-5 pb-4">
        <Segmented
          size="sm"
          value={what}
          onChange={(v) => {
            setWhat(v);
            setMax(20);
          }}
          options={[
            { value: "events", label: "What can happen" },
            { value: "actions", label: "What it can suggest" },
          ]}
        />
        <Input
          aria-label="Find in the list"
          placeholder="Find"
          className="w-full sm:w-56"
          value={find}
          onChange={(e) => setFind(e.target.value)}
        />
      </div>
      <DataTable
        label="What a skill can refer to"
        rows={rows.slice(0, max)}
        rowKey={(r) => r.key}
        empty={<p className="px-5 py-6 text-[14px] text-muted">Nothing by that name. Try another word.</p>}
        hasMore={rows.length > max}
        onMore={() => setMax(max + 50)}
        columns={[
          {
            header: what === "events" ? "What happens" : "Action",
            cell: (r) => (
              <span className="block">
                <span className="block font-medium">{r.title}</span>
                <span className="block font-mono text-[12.5px] font-normal break-all text-muted">{r.key}</span>
              </span>
            ),
          },
          { header: what === "events" ? "Details it carries" : "Department", cell: (r) => r.more },
        ]}
      />
    </Section>
  );
}
