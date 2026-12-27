/** For our staff: check the licence of whoever asks to take expert cases, and what a lawyer said per country. */
import { BadgeCheck } from "lucide-react";
import { useState } from "react";
import { DataTable, FormSheet, HubPage, LoadedList, Section, useParam } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Segmented, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate, sentence } from "@/lib/format";
import { useAction, useList } from "@/lib/queries";
import { CountriesTab } from "./countries";
import { countryName, kindWord } from "./words";

interface Professional {
  id: string;
  name: string;
  kind: string;
  licence_no: string;
  country: string;
  response_hours: number;
  status: string;
  rating: number | null;
  ratings: number;
  missed_response_times: number;
  applied_at: string;
}
const LIST = "/api/v1/desk/professionals";

export function Page() {
  return (
    <HubPage
      title="Licences"
      subtitle="Nobody sees a client's case until one of us has checked their licence."
      tabs={[
        { id: "people", label: "People", render: () => <People /> },
        { id: "countries", label: "Countries", render: () => <CountriesTab /> },
      ]}
    />
  );
}

function StatusBadge({ status }: { status: string }) {
  if (status === "verified") return <Badge tone="good">Checked</Badge>;
  if (status === "pending") return <Badge tone="warning">To check</Badge>;
  if (status === "suspended") return <Badge tone="critical">Stopped</Badge>;
  return <Badge>{sentence(status)}</Badge>;
}

function People() {
  const [shown, setShown] = useParam("show");
  const show = shown === "all" ? "all" : "pending";
  const list = useList<Professional>(show === "all" ? LIST : `${LIST}?status=pending`);
  const [busy, setBusy] = useState<string | null>(null);
  const verify = useAction((id: string) => api.post(`${LIST}/${id}/verify`), {
    invalidate: ["/api/v1/desk"],
    success: "Checked. They can take cases now.",
  });
  const [stopping, setStopping] = useState<Professional | null>(null);
  return (
    <Section
      title="Professionals"
      subtitle="Look the licence number up with the body that gave it, in that country, before you mark it checked."
      flush
    >
      <div className="px-5 pb-3">
        <Segmented
          size="sm"
          value={show}
          onChange={(v) => setShown(v === "all" ? "all" : null)}
          options={[
            { value: "pending", label: "To check" },
            { value: "all", label: "Everyone" },
          ]}
        />
      </div>
      <LoadedList list={list}>
        {(rows) => (
          <DataTable
            label="Professionals"
            rows={rows}
            rowKey={(p) => p.id}
            hasMore={list.hasMore}
            onMore={list.more}
            loadingMore={list.loadingMore}
            empty={
              <EmptyState
                icon={<BadgeCheck className="size-6" />}
                title={show === "all" ? "Nobody has joined yet" : "No licence to check"}
                body="Accountants, lawyers and others who ask to take cases show up here."
              />
            }
            columns={[
              {
                header: "Name",
                cell: (p) => (
                  <span className="block">
                    <span className="block font-medium">{p.name}</span>
                    <span className="block text-[13px] text-muted-foreground">{kindWord(p.kind)}</span>
                  </span>
                ),
              },
              {
                header: "Licence",
                cell: (p) => (
                  <span className="block">
                    <span className="block font-mono text-[13px] break-all select-all">{p.licence_no}</span>
                    <span className="block text-[13px] text-muted-foreground">{countryName(p.country)}</span>
                  </span>
                ),
              },
              { header: "Asked", className: "whitespace-nowrap", cell: (p) => formatDate(p.applied_at) },
              ...(show === "all"
                ? [
                    {
                      header: "So far",
                      cell: (p: Professional) => (
                        <span className="block text-[13px]">
                          <span className="block">
                            {p.rating == null ? "Not rated yet" : `Rated ${p.rating} of 5 (${p.ratings})`}
                          </span>
                          {p.missed_response_times ? (
                            <span className="block text-warning">Late answers: {p.missed_response_times}</span>
                          ) : null}
                        </span>
                      ),
                    },
                    { header: "Status", cell: (p: Professional) => <StatusBadge status={p.status} /> },
                  ]
                : []),
              {
                header: "",
                align: "right" as const,
                cell: (p) => (
                  <span className="inline-flex flex-wrap justify-end gap-2">
                    {p.status === "suspended" ? null : (
                      <Button size="sm" variant="ghost" onClick={() => setStopping(p)}>
                        {p.status === "pending" ? "Turn down" : "Stop"}
                      </Button>
                    )}
                    {p.status === "verified" ? null : (
                      <Button
                        size="sm"
                        variant="primary"
                        loading={verify.isPending && busy === p.id}
                        disabled={verify.isPending}
                        onClick={async () => {
                          const sure = await ask({
                            title: `Is ${p.name}'s licence real and valid?`,
                            body: `Say yes only if the body that gives licences in ${countryName(p.country)} confirms ${p.licence_no}, under this name. They can read clients' cases from then on.`,
                            confirmLabel: "Yes, I checked it",
                          });
                          if (sure) {
                            setBusy(p.id);
                            verify.mutate(p.id);
                          }
                        }}
                      >
                        Mark checked
                      </Button>
                    )}
                  </span>
                ),
              },
            ]}
          />
        )}
      </LoadedList>
      {stopping ? <StopSheet key={stopping.id} p={stopping} onClose={() => setStopping(null)} /> : null}
    </Section>
  );
}

function StopSheet({ p, onClose }: { p: Professional; onClose: () => void }) {
  const [reason, setReason] = useState("");
  const isNew = p.status === "pending";
  const stop = useAction(() => api.post(`${LIST}/${p.id}/stop`, { reason: reason.trim() }), {
    invalidate: ["/api/v1/desk"],
    success: isNew ? "Turned down. We told them why." : "Stopped. We told them why.",
    onSuccess: onClose,
  });
  return (
    <FormSheet
      open
      onClose={onClose}
      title={isNew ? `Turn down ${p.name}` : `Stop ${p.name}`}
      subtitle={
        isNew
          ? "They can't see any case. You can still mark them checked later."
          : "They stop seeing every case at once. What they had taken goes back to the queue for someone else."
      }
      submit={isNew ? "Turn down" : "Stop them"}
      pending={stop.isPending}
      disabled={reason.trim().length < 3}
      onSubmit={() => stop.mutate()}
    >
      <Field label="Why" hint="We email them this, word for word.">
        {(id) => <Textarea id={id} maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} />}
      </Field>
    </FormSheet>
  );
}
