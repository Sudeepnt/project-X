/** Short links: a short address that counts how many people pressed it, and where they came from. */
import { Plus } from "lucide-react";
import { useState } from "react";
import { DataTable, FormSheet, Loaded, Section } from "@/components/kit";
import { Button, EmptyState, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate, formatNumber, sentence } from "@/lib/format";
import { gpath, useAction, useApi } from "@/lib/queries";
import { CopyButton } from "./parts";
import type { ShortLink } from "./types";

export function ShortLinksTab({ bid }: { bid: string }) {
  const path = gpath(bid, "/links");
  const q = useApi<{ items: ShortLink[] }>(path);
  const [adding, setAdding] = useState(false);
  const add = (
    <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
      New short link
    </Button>
  );
  return (
    <Loaded query={q}>
      {(data) => (
        <>
          <Section
            title="Short links"
            subtitle="Put one in a post or a profile instead of the long address, and see how many people pressed it."
            action={data.items.length ? add : undefined}
            flush
          >
            <DataTable
              label="Short links"
              rows={data.items}
              rowKey={(l) => l.id}
              columns={[
                {
                  header: "Link",
                  cell: (l) => (
                    <span>
                      <span className="font-medium">{l.label || "No note"}</span>
                      <span className="flex flex-wrap items-center gap-x-1 text-xs text-muted-foreground">
                        <span className="break-all">{l.short_url.replace(/^https?:\/\//, "")}</span>
                        <CopyButton text={l.short_url} what="the short link" />
                      </span>
                    </span>
                  ),
                },
                {
                  header: "Leads to",
                  cell: (l) => (
                    <span className="block max-w-xs truncate text-foreground/80" title={l.destination}>
                      {l.destination.replace(/^https?:\/\//, "")}
                    </span>
                  ),
                  wide: true,
                },
                { header: "Posted on", cell: (l) => (l.platform ? sentence(l.platform) : "Not said") },
                { header: "Pressed", cell: (l) => formatNumber(l.clicks), align: "right" },
                { header: "Made", cell: (l) => formatDate(l.created_at), align: "right", wide: true },
              ]}
              empty={
                <EmptyState
                  title="No short links yet"
                  body="A short link counts how many people pressed it, and where they came from."
                  action={add}
                />
              }
            />
          </Section>
          {data.items.length ? (
            <p className="px-1 text-xs text-muted-foreground">A short link cannot be changed or removed once made.</p>
          ) : null}
          <NewLink bid={bid} open={adding} onClose={() => setAdding(false)} />
        </>
      )}
    </Loaded>
  );
}

function NewLink({ bid, open, onClose }: { bid: string; open: boolean; onClose: () => void }) {
  const [destination, setDestination] = useState("");
  const [platform, setPlatform] = useState("");
  const [label, setLabel] = useState("");
  const make = useAction(
    () =>
      api.post<ShortLink>(gpath(bid, "/links"), {
        destination: destination.trim(),
        ...(platform.trim() ? { platform: platform.trim().toLowerCase() } : {}),
        ...(label.trim() ? { label: label.trim() } : {}),
      }),
    {
      invalidate: [gpath(bid, "/links")],
      success: "Short link made",
      onSuccess: () => {
        setDestination("");
        setPlatform("");
        setLabel("");
        onClose();
      },
    },
  );
  const bad = !!destination.trim() && !/^https?:\/\/\S+/.test(destination.trim());
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="New short link"
      submit="Make the link"
      pending={make.isPending}
      disabled={!destination.trim() || bad}
      onSubmit={() => make.mutate()}
    >
      <Field
        label="Address to send people to"
        hint="The full address, for example your website or a campaign page."
        error={bad ? "It must start with http:// or https://" : null}
      >
        {(id) => (
          <Input
            id={id}
            autoFocus
            inputMode="url"
            autoCapitalize="none"
            spellCheck={false}
            maxLength={2000}
            value={destination}
            onChange={(e) => setDestination(e.target.value)}
          />
        )}
      </Field>
      <Field
        label="Where you will post it"
        hint="One word, such as instagram, newsletter or whatsapp. It tells you where people came from."
      >
        {(id) => <Input id={id} maxLength={30} value={platform} onChange={(e) => setPlatform(e.target.value)} />}
      </Field>
      <Field label="A note for yourself">
        {(id) => <Input id={id} maxLength={200} value={label} onChange={(e) => setLabel(e.target.value)} />}
      </Field>
    </FormSheet>
  );
}
