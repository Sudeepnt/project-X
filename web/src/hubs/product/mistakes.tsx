/** Mistakes: everything that went wrong anywhere in the business, written down once and closed with a reason. */
import { NotebookPen } from "lucide-react";
import { useState } from "react";
import { DataTable, FormSheet, LoadedList, Section, useParam } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input, Segmented, Select, Switch } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { bpath, useAction, useApi, useMe } from "@/lib/queries";
import { useMistakes } from "./data";
import { productRecord } from "./links";
import type { BusinessRecord, Mistake } from "./types";
import {
  departmentOptions,
  departmentWord,
  mistakeKindWord,
  mistakeTitle,
  RowTitle,
  SeriousBadge,
  useGo,
} from "./words";

type Show = "open" | "closed" | "all";
const VIEWS: { value: Show; label: string }[] = [
  { value: "open", label: "Open" },
  { value: "closed", label: "Closed" },
  { value: "all", label: "All" },
];

export function MistakesTab({ bid }: { bid: string }) {
  const [writing, setWriting] = useState(false);
  const [asked, setShow] = useParam("show");
  const show = VIEWS.find((v) => v.value === asked)?.value ?? "open";
  const [part, setPart] = useParam("part");
  const mistakes = useMistakes(bid, show, part ?? "");
  const go = useGo();
  const write = (
    <Button variant="primary" onClick={() => setWriting(true)}>
      Write down a mistake
    </Button>
  );
  return (
    <>
      <Section
        title="Mistakes"
        subtitle="What went wrong anywhere in the business. Each stays open until someone says why, and what changed."
        action={write}
        flush
      >
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 pb-3">
          <Segmented size="sm" value={show} onChange={(v) => setShow(v === "open" ? null : v)} options={VIEWS} />
          <div className="w-full sm:w-64">
            <Select aria-label="Part of the business" value={part ?? ""} onChange={(e) => setPart(e.target.value)}>
              <option value="">Every part of the business</option>
              {departmentOptions(true).map((d) => (
                <option key={d.value} value={d.value}>
                  {d.label}
                </option>
              ))}
            </Select>
          </div>
        </div>
        <LoadedList list={mistakes}>
          {(rows) => (
            <DataTable
              label="Mistakes"
              rows={rows}
              rowKey={(m) => m.id}
              onRowClick={(m) => go(productRecord(bid, m.id))}
              hasMore={mistakes.hasMore}
              onMore={mistakes.more}
              loadingMore={mistakes.loadingMore}
              empty={
                <EmptyState
                  icon={<NotebookPen className="size-6" aria-hidden />}
                  title={show === "closed" ? "None closed yet" : "Nothing open"}
                  body={
                    show === "closed"
                      ? "Open one and say why it happened and what you changed. It is then kept here."
                      : "When something goes wrong, a missed deadline, a page that went down, a message that failed, it is written here. You can also write one down yourself."
                  }
                  action={show === "closed" ? undefined : write}
                />
              }
              columns={[
                {
                  header: "What happened",
                  cell: (m) => <RowTitle title={mistakeTitle(m)} under={mistakeKindWord(m.kind)} />,
                },
                { header: "Part of the business", wide: true, cell: (m) => departmentWord(m.module) },
                {
                  header: "How serious",
                  cell: (m) => (
                    <span className="inline-flex flex-wrap gap-1">
                      <SeriousBadge value={m.severity} />
                      {m.rescued ? <Badge tone="warning">Finished by hand</Badge> : null}
                    </span>
                  ),
                },
                {
                  header: "When",
                  align: "right",
                  className: "whitespace-nowrap",
                  cell: (m) => formatDate(m.occurred_at),
                },
              ]}
            />
          )}
        </LoadedList>
      </Section>
      <ShareSwitch bid={bid} />
      {writing ? <WriteSheet bid={bid} onClose={() => setWriting(false)} /> : null}
    </>
  );
}

/** The owner may turn every closed mistake into a draft post. */
function ShareSwitch({ bid }: { bid: string }) {
  const path = `/api/v1/b/${bid}`;
  const business = useApi<BusinessRecord>(path);
  const me = useMe();
  const owner = me.data?.businesses.find((b) => b.id === bid)?.role === "owner";
  const save = useAction(
    (on: boolean) =>
      api.put<{ mistakes_become_posts: boolean }>(bpath(bid, "/incidents-settings"), { mistakes_become_posts: on }),
    {
      invalidate: [path],
      success: (r) =>
        r.mistakes_become_posts
          ? "On. The next mistake you close becomes a draft post."
          : "Off. Closed mistakes stay between you and your team.",
    },
  );
  if (!business.data) return null;
  const on = save.isPending ? !!save.variables : !!business.data.settings?.incidents?.mistakes_become_posts;
  return (
    <Section title="Share what you learn">
      <div className="flex items-center justify-between gap-4">
        <div className="min-w-0">
          <p className="text-sm font-medium">Turn each closed mistake into a draft post</p>
          <p className="mt-0.5 max-w-xl text-[13px] text-muted-foreground">
            An honest note about what went wrong and what you changed. It is always a draft: nothing is posted without
            your yes.
          </p>
          {me.data && !owner ? (
            <p className="mt-1 text-[13px] text-muted-foreground">Only the owner can change this.</p>
          ) : null}
        </div>
        <Switch
          checked={on}
          disabled={!owner || save.isPending}
          onCheckedChange={(v) => save.mutate(v)}
          label="Turn each closed mistake into a draft post"
        />
      </div>
    </Section>
  );
}

const SERIOUS = [
  { value: "0.2", label: "Small: a nuisance, nobody lost anything" },
  { value: "0.5", label: "Medium: a customer noticed, or work was lost" },
  { value: "1", label: "Serious: it cost money, trust or a deadline" },
];

function WriteSheet({ bid, onClose }: { bid: string; onClose: () => void }) {
  const [title, setTitle] = useState("");
  const [module, setModule] = useState("");
  const [severity, setSeverity] = useState("0.5");
  const [rescued, setRescued] = useState(false);
  const save = useAction(
    () =>
      api.post<Mistake>(bpath(bid, "/incidents"), {
        title: title.trim(),
        module,
        severity: Number(severity),
        rescued,
      }),
    { invalidate: [bpath(bid, "/incidents")], success: "Written down", onSuccess: onClose },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Write down a mistake"
      subtitle="Say what happened, not who did it. The point is that it does not happen twice."
      submit="Write it down"
      pending={save.isPending}
      disabled={title.trim().length < 3 || !module}
      onSubmit={() => save.mutate()}
    >
      <Field label="What happened?" hint="For example: The Friday order went to the wrong address.">
        {(id) => <Input id={id} value={title} maxLength={300} required onChange={(e) => setTitle(e.target.value)} />}
      </Field>
      <Field label="Which part of the business?">
        {(id) => (
          <Select id={id} value={module} required onChange={(e) => setModule(e.target.value)}>
            <option value="">Choose one</option>
            {departmentOptions().map((d) => (
              <option key={d.value} value={d.value}>
                {d.label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="How serious was it?">
        {(id) => (
          <Select id={id} value={severity} onChange={(e) => setSeverity(e.target.value)}>
            {SERIOUS.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <HandSwitch on={rescued} set={setRescued} />
    </FormSheet>
  );
}

export function HandSwitch({ on, set }: { on: boolean; set: (v: boolean) => void }) {
  return (
    <div className="flex items-center justify-between gap-4">
      <div>
        <p className="text-sm font-medium">Someone had to finish the work by hand</p>
        <p className="text-[13px] text-muted-foreground">Counted, so you can see where the AI still needs help.</p>
      </div>
      <Switch checked={on} onCheckedChange={set} label="Someone had to finish the work by hand" />
    </div>
  );
}
