/** A data room, as the investor sees it: no sign-in, only the folders the link was made for, until it runs out. */
import { ArrowLeft, Download, FileText, FolderOpen } from "lucide-react";
import { useState } from "react";
import { Button, Card, Skeleton } from "@/components/ui";
import { MonthlyReportView } from "@/hubs/books/report-view";
import type { MonthlyReport } from "@/hubs/books/types";
import { folderName } from "@/hubs/books/words";
import { api, errorMessage } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { formatDate } from "@/lib/format";
import { useParams } from "@/lib/nav";
import { useAction, useApi } from "@/lib/queries";

interface Listing {
  from?: string;
  label: string;
  expires_at: string;
  documents: { id: string; folder: string; title: string; source?: string }[];
}
interface Opened {
  id: string;
  title: string;
  body: MonthlyReport | null;
  download: string | null;
}

function Frame({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen bg-bg px-4 py-8 sm:py-12">
      <main className="mx-auto w-full max-w-3xl">{children}</main>
      <p className="mx-auto mt-8 w-full max-w-3xl text-center text-[12.5px] text-muted">
        Shared privately through {BRAND.name}.
      </p>
    </div>
  );
}

export function Page() {
  const { token } = useParams({ strict: false }) as { token: string };
  const base = `/api/v1/public/data-room/${encodeURIComponent(token)}`;
  const room = useApi<Listing>(base);
  const [doc, setDoc] = useState<Opened | null>(null);
  // Opening a document is counted for the sender, so it happens on a press, never by itself.
  const open = useAction((id: string) => api.get<Opened>(`${base}/${id}`), { onSuccess: setDoc });

  if (room.error)
    return (
      <Frame>
        <Card className="px-6 py-12 text-center">
          <h1 className="text-[22px] font-bold tracking-[-0.02em]">This link does not work any more</h1>
          <p className="mx-auto mt-2 max-w-md text-[14.5px] text-muted">
            {errorMessage(room.error)}. Share links run out after a set number of days, or the sender may have cancelled
            it. Ask the person who sent it for a new one.
          </p>
        </Card>
      </Frame>
    );
  if (!room.data)
    return (
      <Frame>
        <div className="space-y-3" aria-busy>
          <Skeleton className="h-24" />
          <Skeleton className="h-40" />
        </div>
      </Frame>
    );

  const r = room.data;
  const folders = [...new Set(r.documents.map((d) => d.folder))];
  return (
    <Frame>
      <header className="mb-6">
        <p className="text-[13px] font-medium text-muted">Data room</p>
        <h1 className="mt-1 text-[28px] font-bold leading-tight tracking-[-0.03em]">
          {r.from || "Documents shared with you"}
        </h1>
        <p className="mt-1 text-[14.5px] text-text-2">
          Shared with {r.label}. Open until{" "}
          {formatDate(r.expires_at, { day: "numeric", month: "long", year: "numeric" })}.
        </p>
      </header>

      {doc ? (
        <Card className="p-5 sm:p-6">
          <Button
            variant="ghost"
            size="sm"
            icon={<ArrowLeft className="size-4 rtl:rotate-180" aria-hidden />}
            onClick={() => setDoc(null)}
          >
            All documents
          </Button>
          <h2 className="mt-3 mb-5 text-[20px] font-semibold tracking-[-0.02em]">{doc.title}</h2>
          {doc.body?.profit_and_loss ? (
            <MonthlyReportView report={doc.body} />
          ) : doc.download ? (
            <div>
              <a
                href={doc.download}
                target="_blank"
                rel="noreferrer"
                className="inline-flex h-11 items-center gap-2 rounded-[12px] bg-accent-fill px-5 text-[15px] font-medium text-white hover:brightness-110"
              >
                <Download className="size-4" aria-hidden />
                Open the file
              </a>
              <p className="mt-3 text-[13px] text-muted">
                The file opens in a new tab. This button works for ten minutes; after that, go back and open the
                document again.
              </p>
            </div>
          ) : (
            <p className="text-[14.5px] text-muted">This document has nothing to show.</p>
          )}
        </Card>
      ) : r.documents.length ? (
        <div className="space-y-5">
          {folders.map((f) => (
            <Card key={f} className="overflow-hidden">
              <h2 className="flex items-center gap-2 px-5 pt-4 pb-2 text-[15px] font-semibold">
                <FolderOpen className="size-4 text-muted" aria-hidden />
                {folderName(f)}
              </h2>
              <ul className="divide-y divide-hairline border-t border-hairline">
                {r.documents
                  .filter((d) => d.folder === f)
                  .map((d) => (
                    <li key={d.id}>
                      <button
                        type="button"
                        disabled={open.isPending}
                        onClick={() => open.mutate(d.id)}
                        className="flex w-full items-center justify-between gap-3 px-5 py-3 text-start text-[14.5px] hover:bg-fill-2 focus-visible:bg-fill-2 focus-visible:outline-none disabled:opacity-60"
                      >
                        <span className="flex min-w-0 items-center gap-2.5">
                          <FileText className="size-4 shrink-0 text-muted" aria-hidden />
                          <span className="truncate">{d.title}</span>
                        </span>
                        <span className="shrink-0 text-[13px] font-medium text-accent">
                          {d.source === "report" ? "Read" : "Open"}
                        </span>
                      </button>
                    </li>
                  ))}
              </ul>
            </Card>
          ))}
        </div>
      ) : (
        <Card className="px-6 py-12 text-center">
          <h2 className="text-[17px] font-semibold">No documents here yet</h2>
          <p className="mx-auto mt-1 max-w-md text-[14px] text-muted">
            The folders shared with you are empty for now. Documents added to them show up here.
          </p>
        </Card>
      )}
    </Frame>
  );
}
