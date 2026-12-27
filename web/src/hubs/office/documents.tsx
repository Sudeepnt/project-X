/** Documents: filed by their name, found again by a word, and pointed out when they no longer have to be kept. */
import { FileText, Search, Upload } from "lucide-react";
import { useEffect, useState } from "react";
import { type Column, DataTable, FormSheet, LoadedList, Section, useParam } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input, Segmented, Select } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDay } from "@/lib/format";
import { bpath, useAction, useList } from "@/lib/queries";
import { officePaths } from "./parts";
import type { Doc } from "./types";
import { FOLDERS, fileSize, folderWord } from "./words";

export function DocumentsTab({ bid, onOpen }: { bid: string; onOpen: (id: string) => void }) {
  const [show, setShow] = useParam("show");
  const [folder, setFolder] = useState("");
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setQ(typed.trim()), 300);
    return () => clearTimeout(t);
  }, [typed]);
  const query = new URLSearchParams();
  if (q) query.set("q", q);
  if (folder) query.set("folder", folder);
  if (show === "past") query.set("status", "review");
  const list = useList<Doc>(bpath(bid, `/admin/documents?${query}`));
  const narrowed = !!q || !!folder;
  const add = (
    <Button variant="primary" icon={<Upload className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
      Add a document
    </Button>
  );
  const columns: Column<Doc>[] = [
    {
      header: "Document",
      cell: (d) => (
        <span>
          <span className="block font-medium break-words">{d.title}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">{folderWord(d.folder)}</span>
        </span>
      ),
    },
    { header: "Dated", cell: (d) => <span className="tabular">{formatDay(d.date)}</span> },
    {
      header: "Keep until",
      cell: (d) =>
        d.keep_until ? (
          <span className="tabular">
            {formatDay(d.keep_until)} {d.status === "review" ? <Badge tone="warning">Time is up</Badge> : null}
          </span>
        ) : (
          <span className="text-muted-foreground">For good</span>
        ),
    },
    { header: "Size", cell: (d) => <span className="tabular">{fileSize(d.size)}</span>, wide: true },
  ];
  return (
    <>
      <Section
        title="Documents"
        subtitle="Receipts, agreements and certificates in one place. Each is put in a folder by its name and kept as long as is usual for that kind of paper."
        action={add}
        flush
      >
        <div className="flex flex-wrap items-center gap-3 px-5 pb-4">
          <Segmented
            value={show === "past" ? "past" : "all"}
            onChange={(v) => setShow(v === "past" ? "past" : null)}
            options={[
              { value: "all", label: "All" },
              { value: "past", label: "Past their time" },
            ]}
          />
          <div className="relative min-w-48 flex-1">
            <Search className="pointer-events-none absolute start-3 top-3 size-4 text-muted-foreground" aria-hidden />
            <Input
              aria-label="Find a document"
              placeholder="Find by name"
              className="ps-9"
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
            />
          </div>
          <Select aria-label="Folder" className="w-auto" value={folder} onChange={(e) => setFolder(e.target.value)}>
            <option value="">Every folder</option>
            {FOLDERS.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </Select>
        </div>
        <LoadedList list={list} rows={4}>
          {(rows) => (
            <DataTable
              label="Documents"
              rows={rows}
              columns={columns}
              rowKey={(d) => d.id}
              onRowClick={(d) => onOpen(d.id)}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              empty={
                narrowed ? (
                  <EmptyState title="No document like that" body="Try another word, or look in every folder." />
                ) : show === "past" ? (
                  <EmptyState
                    title="Nothing is past its time"
                    body="When a document no longer has to be kept, it shows up here so you can keep it longer or delete it."
                  />
                ) : (
                  <EmptyState
                    icon={<FileText className="size-5" aria-hidden />}
                    title="No documents yet"
                    body="Add a receipt, a signed agreement or a certificate. You will find it again by any word in its name."
                    action={add}
                  />
                )
              }
            />
          )}
        </LoadedList>
      </Section>
      {adding ? <AddForm bid={bid} onClose={() => setAdding(false)} onMade={onOpen} /> : null}
    </>
  );
}

interface Filed {
  id: string;
  folder: string;
  duplicate: boolean;
  keep_until: string | null;
}
const MAX = 25 * 1024 * 1024;

function AddForm({ bid, onClose, onMade }: { bid: string; onClose: () => void; onMade: (id: string) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [day, setDay] = useState("");
  const tooBig = !!file && file.size > MAX;
  const save = useAction(
    () => {
      const form = new FormData();
      form.set("file", file as File);
      form.set("title", title.trim());
      if (day) form.set("document_date", day);
      return api.post<Filed>(bpath(bid, "/admin/documents"), form);
    },
    {
      invalidate: officePaths(bid),
      success: (r) => (r.duplicate ? "You already have this file. Here it is." : `Filed under ${folderWord(r.folder)}`),
      onSuccess: (r) => {
        onClose();
        onMade(r.id);
      },
    },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Add a document"
      subtitle="The name decides the folder and how long it is kept. You can change both afterwards."
      submit="Add document"
      pending={save.isPending}
      disabled={!file || tooBig}
      onSubmit={() => save.mutate()}
    >
      <Field label="File" error={tooBig ? "That file is over 25 MB. Make it smaller or split it." : null}>
        {(id) => (
          <input
            id={id}
            type="file"
            className="block w-full rounded-lg border border-border bg-card p-2 text-sm text-foreground/80 file:me-3 file:rounded-md file:border-0 file:bg-accent file:px-3 file:py-1.5 file:text-[13px] file:font-medium file:text-foreground"
            onChange={(e) => {
              const f = e.target.files?.[0] ?? null;
              setFile(f);
              if (f && !title) setTitle(f.name.replace(/\.[a-z0-9]{1,5}$/i, "").replace(/[_-]+/g, " "));
            }}
          />
        )}
      </Field>
      <Field label="Name" hint="Say what it is, such as “Rent agreement, Mill Street” or “Oven invoice, March”.">
        {(id) => <Input id={id} maxLength={300} value={title} onChange={(e) => setTitle(e.target.value)} />}
      </Field>
      <Field
        label="Date on the document"
        hint="Left empty, today is used. How long it is kept is counted from this day."
      >
        {(id) => <Input id={id} type="date" value={day} onChange={(e) => setDay(e.target.value)} />}
      </Field>
    </FormSheet>
  );
}

/** Put a document right: its name, its folder, how long it is kept. */
export function DocForm({ bid, doc, onClose }: { bid: string; doc: Doc; onClose: () => void }) {
  const [f, setF] = useState({
    title: doc.title,
    folder: doc.folder,
    date: doc.date,
    keep: doc.keep_until ?? "",
  });
  const set = (patch: Partial<typeof f>) => setF((old) => ({ ...old, ...patch }));
  const known = FOLDERS.some(([v]) => v === f.folder);
  const save = useAction(
    () =>
      api.patch(bpath(bid, `/admin/documents/${doc.id}`), {
        title: f.title.trim(),
        ...(known ? { folder: f.folder } : {}),
        document_date: f.date,
        keep_until: f.keep || null,
      }),
    { invalidate: officePaths(bid), success: "Saved", onSuccess: onClose },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Change this document"
      submit="Save"
      pending={save.isPending}
      disabled={!f.title.trim() || !f.date}
      onSubmit={() => save.mutate()}
    >
      <Field label="Name">
        {(id) => <Input id={id} maxLength={300} value={f.title} onChange={(e) => set({ title: e.target.value })} />}
      </Field>
      <Field label="Folder">
        {(id) => (
          <Select id={id} value={f.folder} onChange={(e) => set({ folder: e.target.value })}>
            {known ? null : <option value={f.folder}>{folderWord(f.folder)}</option>}
            {FOLDERS.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Date on the document">
        {(id) => <Input id={id} type="date" value={f.date} onChange={(e) => set({ date: e.target.value })} />}
      </Field>
      <Field
        label="Keep until"
        hint="Empty means for good. The usual times are filled in for you; ask your accountant if you are unsure."
      >
        {(id) => <Input id={id} type="date" value={f.keep} onChange={(e) => set({ keep: e.target.value })} />}
      </Field>
    </FormSheet>
  );
}

export function useDeleteDoc(bid: string, doc: Doc, onDone: () => void) {
  const drop = useAction(() => api.delete(bpath(bid, `/admin/documents/${doc.id}`)), {
    success: "Deleted",
    onSuccess: onDone,
    // Not the open record itself: it is gone, and asking for it again would only fail.
    invalidate: [bpath(bid, "/admin/documents"), bpath(bid, "/cockpit")],
  });
  const go = async () => {
    const sure = await ask({
      title: `Delete “${doc.title}”?`,
      body: "The file is gone for good. Copies in older backups go as those are replaced.",
      confirmLabel: "Delete it",
      destructive: true,
    });
    if (sure) drop.mutate();
  };
  return { go, pending: drop.isPending };
}
