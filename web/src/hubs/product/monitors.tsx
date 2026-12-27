/** Is it up? Web addresses that must keep working, looked at every few minutes. */
import { Activity } from "lucide-react";
import { useState } from "react";
import { DataTable, FormSheet, Loaded, Section } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input, Select } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDateTime, formatPercent, timeAgo } from "@/lib/format";
import { bpath, useAction } from "@/lib/queries";
import { refresh, useMonitors } from "./data";
import { productPath, websitePath } from "./links";
import type { Monitor } from "./types";
import { downReason, Go, MonitorBadge, RowTitle } from "./words";

const EVERY = [
  { value: 1, label: "Every minute" },
  { value: 5, label: "Every 5 minutes" },
  { value: 15, label: "Every 15 minutes" },
  { value: 30, label: "Every half hour" },
  { value: 60, label: "Every hour" },
];

export function MonitorsTab({ bid }: { bid: string }) {
  const [adding, setAdding] = useState(false);
  const monitors = useMonitors(bid);
  const stop = useAction((m: Monitor) => api.delete(bpath(bid, `/product/monitors/${m.id}`)), {
    invalidate: refresh(bid, "/product/monitors"),
    success: "Stopped watching it",
  });
  const askStop = async (m: Monitor) => {
    const sure = await ask({
      title: `Stop watching ${m.name}?`,
      body: "Nobody will tell you if it goes down. You can add it again later, but its history starts over.",
      confirmLabel: "Stop watching",
    });
    if (sure) stop.mutate(m);
  };
  const add = (
    <Button variant="primary" onClick={() => setAdding(true)}>
      Watch an address
    </Button>
  );
  return (
    <>
      <Section
        title="Is it up?"
        subtitle="Your website, order page or app. If one stops answering twice in a row, you are told and it goes in your mistakes log."
        action={add}
        flush
      >
        <Loaded query={monitors}>
          {(data) => (
            <DataTable
              label="Addresses being watched"
              rows={data.items}
              rowKey={(m) => m.id}
              empty={
                <EmptyState
                  icon={<Activity className="size-6" aria-hidden />}
                  title="Nothing is being watched"
                  body="Add your website or order page and it is opened every few minutes, day and night. You hear about it before your customers tell you."
                  action={add}
                />
              }
              columns={[
                {
                  header: "Address",
                  cell: (m) => <RowTitle title={m.name} under={<span className="break-all">{m.url}</span>} />,
                },
                {
                  header: "Now",
                  cell: (m) => (
                    <span className="block max-w-64">
                      {m.status === "unknown" && m.last_error ? (
                        <Badge tone="warning">Did not answer once</Badge>
                      ) : (
                        <MonitorBadge value={m.status} />
                      )}
                      {m.status === "down" ? (
                        <span className="mt-1 block text-[13px] text-muted-foreground">
                          {downReason(m.last_error)}
                          {m.down_since ? ` Since ${formatDateTime(m.down_since)}.` : ""}
                        </span>
                      ) : m.last_error ? (
                        <span className="mt-1 block text-[13px] text-muted-foreground">
                          {downReason(m.last_error)} We look again before calling it down.
                        </span>
                      ) : null}
                    </span>
                  ),
                },
                {
                  header: "Up, last 30 days",
                  align: "right",
                  className: "whitespace-nowrap",
                  cell: (m) => (m.uptime_30d === null ? "—" : formatPercent(m.uptime_30d / 100)),
                },
                {
                  header: "Last looked",
                  className: "whitespace-nowrap",
                  cell: (m) => (m.last_checked_at ? timeAgo(m.last_checked_at) : "Within a minute or two"),
                },
                {
                  header: "",
                  align: "right",
                  cell: (m) => (
                    <Button size="sm" onClick={() => askStop(m)} aria-label={`Stop watching ${m.name}`}>
                      Stop watching
                    </Button>
                  ),
                },
              ]}
            />
          )}
        </Loaded>
      </Section>
      <p className="px-1 text-[13px] text-muted-foreground">
        When something went down, it stays in <Go to={productPath(bid, "mistakes")}>Mistakes</Go> until someone says
        why. To change your site, go to <Go to={websitePath(bid)}>Website</Go>.
      </p>
      {adding ? <WatchSheet bid={bid} onClose={() => setAdding(false)} /> : null}
    </>
  );
}

function WatchSheet({ bid, onClose }: { bid: string; onClose: () => void }) {
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [every, setEvery] = useState(5);
  const [text, setText] = useState("");
  // People type "shop.example"; the server wants the whole address.
  const typed = url.trim();
  const address = typed && !/^[a-z][a-z0-9+.-]*:\/\//i.test(typed) ? `https://${typed}` : typed;
  const save = useAction(
    () =>
      api.post(bpath(bid, "/product/monitors"), {
        name: name.trim(),
        url: address,
        every_minutes: every,
        expect_text: text.trim() || null,
      }),
    {
      invalidate: refresh(bid, "/product/monitors"),
      success: "Watching it. The first look is within a minute or two.",
      onSuccess: onClose,
    },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Watch an address"
      subtitle="Any page the public can open. Pages behind a sign-in cannot be watched."
      submit="Start watching"
      pending={save.isPending}
      disabled={!name.trim() || address.length < 8}
      onSubmit={() => save.mutate()}
    >
      <Field label="Name" hint="What you call it: “Our website”, “Order page”.">
        {(id) => <Input id={id} value={name} maxLength={120} required onChange={(e) => setName(e.target.value)} />}
      </Field>
      <Field label="Web address">
        {(id) => (
          <Input
            id={id}
            inputMode="url"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            placeholder="https://"
            value={url}
            maxLength={490}
            required
            onChange={(e) => setUrl(e.target.value)}
          />
        )}
      </Field>
      <Field label="How often to look">
        {(id) => (
          <Select id={id} value={every} onChange={(e) => setEvery(Number(e.target.value))}>
            {EVERY.map((x) => (
              <option key={x.value} value={x.value}>
                {x.label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field
        label="Words that must be on the page"
        hint="Optional. Something always there, like your business name, so an error page does not count as working. Capital letters matter."
      >
        {(id) => <Input id={id} value={text} maxLength={200} onChange={(e) => setText(e.target.value)} />}
      </Field>
    </FormSheet>
  );
}
