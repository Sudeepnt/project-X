/** Backups: a full copy every week, read back to be sure it is whole, and a copy to take with you. */
import { DatabaseBackup } from "lucide-react";
import { type Column, DataTable, Loaded, Section } from "@/components/kit";
import { Button, EmptyState, Switch } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDateTime, formatNumber } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Out, officePaths, Pill, useOfficeSettings } from "./parts";
import type { Backup } from "./types";
import { backupWord, fileSize } from "./words";

export function BackupsTab({ bid }: { bid: string }) {
  const list = useApi<{ items: Backup[] }>(bpath(bid, "/admin/backups"));
  const { settings, ready, save } = useOfficeSettings(bid);
  const make = useAction(() => api.post<Backup>(bpath(bid, "/admin/backups")), {
    invalidate: officePaths(bid),
    success: (b) =>
      b.status === "failed" ? "The copy was made, but it failed its check. Try again." : "A copy was made and checked",
  });
  const button = (
    <Button variant="primary" loading={make.isPending} onClick={() => make.mutate()}>
      Make a copy now
    </Button>
  );
  const columns: Column<Backup>[] = [
    { header: "Made", cell: (b) => <span className="font-medium">{formatDateTime(b.made_at)}</span> },
    { header: "Files inside", cell: (b) => <span className="tabular">{formatNumber(b.files)}</span> },
    { header: "Size", cell: (b) => <span className="tabular">{fileSize(b.size)}</span> },
    { header: "Read back", cell: (b) => (b.verified_at ? formatDateTime(b.verified_at) : "Not yet"), wide: true },
    { header: "Result", cell: (b) => <Pill word={backupWord(b.status)} /> },
  ];
  return (
    <>
      <Section
        title="Safe copies of everything"
        subtitle="Each copy holds all your records. It is read back straight away to be sure it is whole. The last eight are kept."
        action={button}
        flush
      >
        <div className="flex items-center justify-between gap-4 px-5 pb-4">
          <span className="text-sm">
            Make one every week by itself
            {settings.weekly_backups === false ? (
              <span className="block text-[13px] text-destructive">
                Off. If something goes wrong, there is only what you copied by hand.
              </span>
            ) : null}
          </span>
          <Switch
            label="Make one every week by itself"
            checked={settings.weekly_backups !== false}
            disabled={!ready || save.isPending}
            onCheckedChange={(on) => save.mutate({ weekly_backups: on })}
          />
        </div>
        <Loaded query={list} rows={3}>
          {(d) => (
            <DataTable
              label="Backups"
              rows={d.items}
              columns={columns}
              rowKey={(b) => b.id}
              empty={
                <EmptyState
                  icon={<DatabaseBackup className="size-5" aria-hidden />}
                  title="No copy yet"
                  body="The first one is made this week. You can also make one now."
                  action={button}
                />
              }
            />
          )}
        </Loaded>
      </Section>
      <Section
        title="Take a copy with you"
        subtitle="Everything you have here in one file, to keep on your own computer or to give to your accountant."
      >
        <Out href={bpath(bid, "/export")} download>
          Download everything
        </Out>
        <p className="mt-2 text-[13px] text-muted-foreground">
          Only the owner can do this. The file holds customers' and staff details, so keep it somewhere safe.
        </p>
      </Section>
    </>
  );
}
