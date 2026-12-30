/** What a tool made: a sentence, the words or facts it found, and the files to take away or hand to another tool. */
import { ArrowRight, Check, Copy, Download, FileText } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { Button, Spinner } from "@/components/ui";
import type { Door, MadeFile, Tool, Use } from "./types";
import { factRows, sizeWord } from "./words";

function CopyText({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      size="sm"
      icon={copied ? <Check className="size-4" aria-hidden /> : <Copy className="size-4" aria-hidden />}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          toast.success("Copied");
          setTimeout(() => setCopied(false), 2000);
        } catch {
          toast.error("Your browser didn't allow copying. Select the text and copy it yourself.");
        }
      }}
    >
      Copy
    </Button>
  );
}

/** Where a file can be fetched from: its address, or the bytes themselves where nothing is stored. */
function useLinks(files: MadeFile[]): (string | null)[] {
  const links = useMemo(
    () =>
      files.map((f) => {
        if (f.url) return f.url;
        if (!f.data) return null;
        const bytes = Uint8Array.from(atob(f.data), (c) => c.charCodeAt(0));
        return URL.createObjectURL(new Blob([bytes]));
      }),
    [files],
  );
  useEffect(
    () => () => {
      for (const link of links) if (link?.startsWith("blob:")) URL.revokeObjectURL(link);
    },
    [links],
  );
  return links;
}

export function Result({
  use,
  door,
  tools,
  onNext,
}: {
  use: Use;
  door: Door;
  /** Every tool, to offer the ones that take what was made. */
  tools: Tool[];
  /** Hand a made file to another tool. Left out where files are not kept. */
  onNext?: (tool: Tool, file: MadeFile) => void;
}) {
  const links = useLinks(use.outputs);
  if (use.status === "waiting" || use.status === "working")
    return (
      <output className="flex items-center gap-3 rounded-lg border border-border px-4 py-6 text-sm" aria-live="polite">
        <Spinner className="size-4" />
        Working on it. Bigger files take longer; this fills in by itself.
      </output>
    );
  if (use.status === "failed")
    return (
      <div role="alert" className="rounded-lg border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm">
        <p className="font-medium">It didn't work</p>
        <p className="mt-1 text-foreground/80">{use.error ?? "Something went wrong. Try again."}</p>
      </div>
    );
  const rows = use.facts ? factRows(use.facts) : [];
  const zip = use.id && door.zip && use.outputs.length > 1 && !use.cleared ? door.zip(use.id) : null;
  return (
    <div className="space-y-4" aria-live="polite">
      {use.note ? <p className="text-sm font-medium break-words">{use.note}</p> : null}
      {use.text ? (
        <div>
          <pre className="max-h-72 overflow-auto rounded-lg border border-border bg-muted/40 p-3 text-[13px] leading-5 whitespace-pre-wrap break-words">
            {use.text.length > 6000 ? `${use.text.slice(0, 6000)}\n…` : use.text}
          </pre>
          <div className="mt-2 flex items-center gap-3">
            <CopyText text={use.text} />
            {use.text.length > 6000 ? (
              <span className="text-[13px] text-muted-foreground">Copy takes all of it, not only what shows.</span>
            ) : null}
          </div>
        </div>
      ) : null}
      {rows.length ? (
        <dl className="divide-y divide-border rounded-lg border border-border text-sm">
          {rows.map(([label, value], n) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: rows are read once, in order
            <div key={n} className="flex flex-wrap gap-x-4 gap-y-0.5 px-3 py-2">
              <dt className="w-40 shrink-0 text-muted-foreground">{label}</dt>
              <dd className="min-w-0 flex-1 break-words">{value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      {use.outputs.length ? (
        <div>
          <ul className="divide-y divide-border rounded-lg border border-border">
            {use.outputs.map((f, n) => {
              const next = onNext && f.id && !use.cleared ? tools.filter((t) => t.ready && takes(t, f.kind)) : [];
              return (
                <li key={f.id ?? `${f.name}-${n}`} className="flex flex-wrap items-center gap-x-3 gap-y-2 px-3 py-2.5">
                  <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                  <div className="min-w-0 flex-1 basis-40">
                    <p className="truncate text-sm font-medium" title={f.name}>
                      {f.name}
                    </p>
                    <p className="text-[13px] text-muted-foreground">{sizeWord(f.size)}</p>
                  </div>
                  {next.length ? <NextTool tools={next} onPick={(t) => onNext?.(t, f)} name={f.name} /> : null}
                  {links[n] ? (
                    <a
                      href={links[n] ?? undefined}
                      download={f.name}
                      className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-border bg-card px-3 text-[13px] font-medium shadow-xs transition-colors hover:bg-muted pointer-coarse:h-10"
                    >
                      <Download className="size-4" aria-hidden />
                      Download<span className="sr-only"> {f.name}</span>
                    </a>
                  ) : (
                    <span className="text-[13px] text-muted-foreground">No longer kept</span>
                  )}
                </li>
              );
            })}
          </ul>
          {zip ? (
            <a
              href={zip}
              download="files.zip"
              className="mt-3 inline-flex h-9 items-center gap-1.5 rounded-lg border border-border bg-card px-3 text-sm font-medium shadow-xs transition-colors hover:bg-muted pointer-coarse:h-10"
            >
              <Download className="size-4" aria-hidden />
              Download all {use.outputs.length} as one ZIP
            </a>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

const takes = (tool: Tool, kind: string) => tool.takes.includes(kind) && tool.files[0] <= 1;

function NextTool({ tools, onPick, name }: { tools: Tool[]; onPick: (t: Tool) => void; name: string }) {
  return (
    <label className="relative inline-flex h-8 items-center gap-1.5 rounded-lg border border-border bg-card px-3 text-[13px] font-medium shadow-xs hover:bg-muted pointer-coarse:h-10">
      <ArrowRight className="size-4" aria-hidden />
      Use in…
      <span className="sr-only"> another tool: {name}</span>
      <select
        className="absolute inset-0 cursor-pointer opacity-0"
        value=""
        onChange={(e) => {
          const tool = tools.find((t) => t.key === e.target.value);
          if (tool) onPick(tool);
        }}
      >
        <option value="" disabled>
          Choose a tool
        </option>
        {tools.map((t) => (
          <option key={t.key} value={t.key}>
            {t.title}
          </option>
        ))}
      </select>
    </label>
  );
}
