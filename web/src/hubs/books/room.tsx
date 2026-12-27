/** The data room: the documents an investor asks for, and the links that let one investor open some of them. */
import { FileText, FolderOpen, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { DataTable, FormSheet, Loaded, Section } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input, Select } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate, formatNumber } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Help, Note } from "./shared";
import type { Room, RoomDocument, RoomLink } from "./types";
import { FOLDER_KEYS, folderName } from "./words";

function AddDocument({ bid, open, onClose }: { bid: string; open: boolean; onClose: () => void }) {
  const [folder, setFolder] = useState(FOLDER_KEYS[0] ?? "finance");
  const [title, setTitle] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const add = useAction(
    () => {
      const form = new FormData();
      form.append("file", file as File);
      form.append("folder", folder);
      form.append("title", title.trim());
      return api.post(bpath(bid, "/finance/data-room/documents/upload"), form);
    },
    {
      invalidate: [bpath(bid, "/finance/data-room")],
      success: "Document added to the data room",
      onSuccess: () => {
        setTitle("");
        setFile(null);
        onClose();
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Add a document"
      subtitle="Only people you give a share link to can open it, and only while the link is live."
      submit="Add document"
      pending={add.isPending}
      disabled={!file}
      onSubmit={() => add.mutate()}
    >
      <Field label="File" hint="A PDF, a Word, Excel or PowerPoint file, or a PNG or JPEG image. Up to 25 MB.">
        {(id) => (
          <input
            id={id}
            type="file"
            accept=".pdf,.docx,.xlsx,.pptx,.png,.jpg,.jpeg"
            className="block w-full text-sm file:me-3 file:rounded-md file:border-0 file:bg-accent file:px-3 file:py-1.5 file:text-[13px] file:font-medium file:text-foreground"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
        )}
      </Field>
      <Field label="Folder">
        {(id) => (
          <Select id={id} value={folder} onChange={(e) => setFolder(e.target.value)}>
            {FOLDER_KEYS.map((f) => (
              <option key={f} value={f}>
                {folderName(f)}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Title" hint="Left empty, the file's name is used.">
        {(id) => <Input id={id} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} />}
      </Field>
    </FormSheet>
  );
}

function ShareSheet({
  bid,
  open,
  onClose,
  onMade,
}: {
  bid: string;
  open: boolean;
  onClose: () => void;
  onMade: (url: string, label: string) => void;
}) {
  const [label, setLabel] = useState("");
  const [folders, setFolders] = useState<string[]>(["finance"]);
  const [days, setDays] = useState("14");
  const n = Number(days);
  const share = useAction(
    () =>
      api.post<{ id: string; url: string }>(bpath(bid, "/finance/data-room/links"), {
        label: label.trim(),
        folders,
        days: n,
      }),
    {
      invalidate: [bpath(bid, "/finance/data-room")],
      onSuccess: (r) => {
        onMade(r.url, label.trim());
        setLabel("");
        onClose();
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Share the data room"
      subtitle="Makes a link for one investor. Anyone who has the link can open the folders you tick until it runs out or you cancel it."
      submit="Make the link"
      pending={share.isPending}
      disabled={!label.trim() || !folders.length || !(n >= 1 && n <= 90)}
      onSubmit={() => share.mutate()}
    >
      <Field label="Who it is for" hint="They see this name at the top of the page.">
        {(id) => <Input id={id} value={label} onChange={(e) => setLabel(e.target.value)} maxLength={200} required />}
      </Field>
      <fieldset>
        <legend className="mb-1.5 text-[13px] font-medium text-foreground/80">Folders they can open</legend>
        <div className="flex flex-wrap gap-x-5 gap-y-2">
          {FOLDER_KEYS.map((f) => (
            <label key={f} className="inline-flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                className="size-4 accent-primary"
                checked={folders.includes(f)}
                onChange={(e) => setFolders(e.target.checked ? [...folders, f] : folders.filter((x) => x !== f))}
              />
              {folderName(f)}
            </label>
          ))}
        </div>
      </fieldset>
      <Field label="Days the link works" hint="From 1 to 90.">
        {(id) => (
          <Input
            id={id}
            inputMode="numeric"
            className="w-24"
            value={days}
            onChange={(e) => setDays(e.target.value.replace(/\D/g, ""))}
          />
        )}
      </Field>
    </FormSheet>
  );
}

const linkState = (l: RoomLink): { label: string; tone: "good" | "neutral" } =>
  l.revoked
    ? { label: "Cancelled", tone: "neutral" }
    : new Date(l.expires_at).getTime() < Date.now()
      ? { label: "Run out", tone: "neutral" }
      : { label: "Live", tone: "good" };

async function copy(url: string) {
  try {
    await navigator.clipboard.writeText(url);
    toast.success("Link copied");
  } catch {
    toast.error("Could not copy. Select the link and copy it by hand.");
  }
}

function Documents({ bid, docs }: { bid: string; docs: RoomDocument[] }) {
  const remove = useAction((id: string) => api.delete(bpath(bid, `/finance/data-room/documents/${id}`)), {
    invalidate: [bpath(bid, "/finance/data-room")],
    success: "Document removed",
  });
  const folders = [
    ...new Set([...FOLDER_KEYS.filter((f) => docs.some((d) => d.folder === f)), ...docs.map((d) => d.folder)]),
  ];
  return (
    <div className="grid gap-x-10 gap-y-5 px-5 pb-5 sm:grid-cols-2">
      {folders.map((f) => (
        <div key={f}>
          <h3 className="mb-1 flex items-center gap-1.5 text-[13px] font-medium text-foreground/80">
            <FolderOpen className="size-4 text-muted-foreground" aria-hidden />
            {folderName(f)}
          </h3>
          <ul className="divide-y divide-border">
            {docs
              .filter((d) => d.folder === f)
              .map((d) => (
                <li key={d.id} className="flex items-center justify-between gap-3 py-2 text-sm">
                  <span className="flex min-w-0 items-center gap-2">
                    <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                    <span className="truncate">{d.title}</span>
                  </span>
                  <span className="flex shrink-0 items-center gap-1">
                    {d.source === "report" ? <Badge>Made by itself</Badge> : null}
                    <button
                      type="button"
                      aria-label={`Remove ${d.title}`}
                      disabled={remove.isPending}
                      className="rounded-full p-1.5 text-muted-foreground hover:bg-muted hover:text-destructive"
                      onClick={async () => {
                        const sure = await ask({
                          title: `Remove ${d.title}?`,
                          body: "Every share link stops showing it at once. A file you added is deleted for good.",
                          confirmLabel: "Remove document",
                          destructive: true,
                        });
                        if (sure) remove.mutate(d.id);
                      }}
                    >
                      <Trash2 className="size-4" aria-hidden />
                    </button>
                  </span>
                </li>
              ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

export function DataRoom({ bid }: { bid: string }) {
  const room = useApi<Room>(bpath(bid, "/finance/data-room"));
  const [adding, setAdding] = useState(false);
  const [sharing, setSharing] = useState(false);
  const [made, setMade] = useState<{ url: string; label: string } | null>(null);
  const revoke = useAction((id: string) => api.post(bpath(bid, `/finance/data-room/links/${id}/revoke`)), {
    invalidate: [bpath(bid, "/finance/data-room")],
    success: "Link cancelled",
  });
  return (
    <>
      <Section title="Data room" action={<Button onClick={() => setAdding(true)}>Add a document</Button>} flush>
        <Help flush>
          The documents an investor asks for, in one place. Each month's report is filed here by itself when the month
          is closed.
        </Help>
        <Loaded query={room} rows={2}>
          {(r) =>
            r.documents.length ? (
              <Documents bid={bid} docs={r.documents} />
            ) : (
              <EmptyState
                icon={<FolderOpen className="size-5" aria-hidden />}
                title="Nothing to share yet"
                body="Add what investors usually ask for: your incorporation papers, the cap table, key contracts. Monthly reports arrive by themselves."
                action={
                  <Button variant="primary" onClick={() => setAdding(true)}>
                    Add a document
                  </Button>
                }
              />
            )
          }
        </Loaded>
      </Section>

      <Section
        title="Share links"
        action={
          <Button variant="primary" onClick={() => setSharing(true)}>
            Share
          </Button>
        }
        flush
      >
        <Help flush>One link per investor, so you can see who opened what and cancel one without the others.</Help>
        {made ? (
          <div className="px-5 pb-4">
            <Note tone="good">
              <p>The link for {made.label} is ready. Send it to them yourself.</p>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <code className="min-w-0 flex-1 basis-64 break-all rounded-md bg-card px-2.5 py-1.5 text-xs text-foreground">
                  {made.url}
                </code>
                <Button size="sm" onClick={() => copy(made.url)}>
                  Copy link
                </Button>
              </div>
            </Note>
          </div>
        ) : null}
        <Loaded query={room} rows={1}>
          {(r) => (
            <DataTable
              label="Share links"
              rows={r.links}
              rowKey={(l) => l.id}
              columns={[
                { header: "For", cell: (l) => l.label },
                { header: "Folders", cell: (l) => l.folders.map(folderName).join(", "), wide: true },
                {
                  header: "Works until",
                  cell: (l) => formatDate(l.expires_at, { day: "numeric", month: "short", year: "numeric" }),
                },
                {
                  header: "Opened",
                  cell: (l) => (l.views === 1 ? "1 document" : `${formatNumber(l.views)} documents`),
                },
                { header: "Status", cell: (l) => <Badge tone={linkState(l).tone}>{linkState(l).label}</Badge> },
                {
                  header: "Link",
                  align: "right",
                  cell: (l) =>
                    l.url ? (
                      <span className="inline-flex flex-wrap justify-end gap-1.5">
                        <Button size="sm" onClick={() => copy(l.url as string)}>
                          Copy link
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={revoke.isPending}
                          onClick={async () => {
                            const sure = await ask({
                              title: `Cancel the link for ${l.label}?`,
                              body: "It stops working at once. You can make them a new one later.",
                              confirmLabel: "Cancel the link",
                              destructive: true,
                            });
                            if (sure) revoke.mutate(l.id);
                          }}
                        >
                          Cancel link
                        </Button>
                      </span>
                    ) : (
                      <span className="text-muted-foreground">No longer works</span>
                    ),
                },
              ]}
              empty={
                <EmptyState
                  title="No links yet"
                  body="Make a link when an investor asks to see your documents. You choose the folders and how many days it works."
                />
              }
            />
          )}
        </Loaded>
      </Section>
      <AddDocument bid={bid} open={adding} onClose={() => setAdding(false)} />
      <ShareSheet
        bid={bid}
        open={sharing}
        onClose={() => setSharing(false)}
        onMade={(url, label) => setMade({ url, label })}
      />
    </>
  );
}
