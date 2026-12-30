/** One tool, opened: add the files, set the few options, press once, take the result. */
import { ArrowDown, ArrowUp, FileText, Upload, X } from "lucide-react";
import { type DragEvent, useEffect, useRef, useState } from "react";
import { Button, Sheet } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useAction, useApi } from "@/lib/queries";
import { defaults, missing, OptionsForm, sent, type Values } from "./options";
import { Result } from "./result";
import type { Door, MadeFile, Tool, Use } from "./types";
import { accepts, howMany, sizeWord } from "./words";

const BIGGEST = 200 * 1024 * 1024;

function Files({
  tool,
  files,
  set,
  earlier,
  dropEarlier,
}: {
  tool: Tool;
  files: File[];
  set: (f: File[]) => void;
  earlier: MadeFile[];
  dropEarlier: (f: MadeFile) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [wrong, setWrong] = useState<string | null>(null);
  const most = tool.files[1];
  const count = files.length + earlier.length;
  const room = most - count;
  const add = (list: FileList | null) => {
    setWrong(null);
    const chosen = [...(list ?? [])];
    if (chosen.some((f) => f.size > BIGGEST))
      return setWrong("One of these is over 200 MB, which is the most a file may be.");
    if (most === 1 ? chosen.length > 1 : chosen.length > room)
      setWrong(most === 1 ? "This tool takes one file at a time." : `This tool takes ${most} files at most.`);
    if (most === 1 && chosen.length) for (const f of earlier) dropEarlier(f);
    set(most === 1 ? chosen.slice(0, 1) : [...files, ...chosen.slice(0, Math.max(room, 0))]);
    if (input.current) input.current.value = "";
  };
  const drop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    add(e.dataTransfer.files);
  };
  const move = (from: number, to: number) => {
    const next = [...files];
    const [f] = next.splice(from, 1);
    if (f) next.splice(to, 0, f);
    set(next);
  };
  return (
    <div>
      {room > 0 || most === 1 ? (
        <label
          onDragOver={(e) => {
            e.preventDefault();
            setOver(true);
          }}
          onDragLeave={() => setOver(false)}
          onDrop={drop}
          className={`flex cursor-pointer flex-col items-center rounded-xl border border-dashed px-4 py-7 text-center transition-colors focus-within:ring-2 focus-within:ring-ring ${over ? "border-foreground bg-muted" : "border-foreground/25 hover:bg-muted/50"}`}
        >
          <Upload className="mb-2 size-5 text-muted-foreground" aria-hidden />
          <span className="text-sm font-medium">
            {!count ? "Choose a file, or drop it here" : most === 1 ? "Choose a different file" : "Add more"}
          </span>
          <span className="mt-0.5 text-[13px] text-muted-foreground">
            {howMany(tool)}: {tool.takes_words}
          </span>
          <input
            ref={input}
            type="file"
            className="sr-only"
            multiple={most > 1}
            accept={accepts(tool)}
            onChange={(e) => add(e.target.files)}
          />
        </label>
      ) : null}
      {wrong ? (
        <p role="alert" className="mt-2 text-[13px] text-destructive">
          {wrong}
        </p>
      ) : null}
      {files.length + earlier.length ? (
        <ul className="mt-3 divide-y divide-border rounded-lg border border-border">
          {earlier.map((f) => (
            <li key={f.id} className="flex items-center gap-2 px-3 py-2">
              <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden />
              <span className="min-w-0 flex-1 truncate text-sm">{f.name}</span>
              <span className="text-[13px] text-muted-foreground">made just now</span>
              <IconButton label={`Take out ${f.name}`} onClick={() => dropEarlier(f)}>
                <X className="size-4" />
              </IconButton>
            </li>
          ))}
          {files.map((f, n) => (
            <li key={`${f.name}-${f.size}-${f.lastModified}`} className="flex items-center gap-1 px-3 py-2">
              <FileText className="me-1 size-4 shrink-0 text-muted-foreground" aria-hidden />
              <span className="min-w-0 flex-1 truncate text-sm" title={f.name}>
                {f.name}
              </span>
              <span className="me-1 text-[13px] text-muted-foreground">{sizeWord(f.size)}</span>
              {files.length > 1 ? (
                <>
                  <IconButton label={`Move ${f.name} up`} disabled={n === 0} onClick={() => move(n, n - 1)}>
                    <ArrowUp className="size-4" />
                  </IconButton>
                  <IconButton
                    label={`Move ${f.name} down`}
                    disabled={n === files.length - 1}
                    onClick={() => move(n, n + 1)}
                  >
                    <ArrowDown className="size-4" />
                  </IconButton>
                </>
              ) : null}
              <IconButton label={`Take out ${f.name}`} onClick={() => set(files.filter((x) => x !== f))}>
                <X className="size-4" />
              </IconButton>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function IconButton({
  label,
  ...props
}: {
  label: string;
  disabled?: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className="flex size-8 shrink-0 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-muted hover:text-foreground disabled:opacity-30 pointer-coarse:size-10"
      {...props}
    />
  );
}

export function ToolSheet({
  tool,
  tools,
  door,
  start,
  onClose,
  onNext,
}: {
  tool: Tool;
  tools: Tool[];
  door: Door;
  /** A file made a moment ago, to work on. */
  start?: MadeFile;
  onClose: () => void;
  onNext?: (tool: Tool, file: MadeFile) => void;
}) {
  const [files, setFiles] = useState<File[]>([]);
  const [earlier, setEarlier] = useState<MadeFile[]>(start ? [start] : []);
  const [values, setValues] = useState<Values>(() => defaults(tool));
  const [use, setUse] = useState<Use | null>(null);
  const [wrong, setWrong] = useState<string | null>(null);
  const waiting = !!use && (use.status === "waiting" || use.status === "working");
  const again = useApi<Use>(waiting && use?.id && door.one ? door.one(use.id) : null, { refetchInterval: 1000 });
  useEffect(() => {
    if (again.data && again.data.status !== use?.status) setUse(again.data);
  }, [again.data, use?.status]);

  const go = useAction(
    async () => {
      const form = new FormData();
      form.append("options", JSON.stringify(sent(tool, values)));
      for (const f of files) form.append("files", f, f.name);
      for (const f of earlier) if (f.id) form.append("earlier", f.id);
      return api.post<Use>(door.use(tool.key), form);
    },
    { invalidate: door.refresh, onSuccess: setUse, quiet: true },
  );
  const count = files.length + earlier.length;
  const short =
    tool.files[0] > count
      ? tool.files[0] === 1
        ? "Add a file first."
        : `Add at least ${tool.files[0]} files.`
      : missing(tool, values);
  const press = () => {
    setWrong(null);
    if (short) return setWrong(short);
    go.mutate(undefined, { onError: (e) => setWrong(errorMessage(e)) });
  };
  const label = tool.title.length <= 26 ? tool.title : "Do it";
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={tool.title}
      subtitle={tool.blurb}
      footer={
        use ? (
          <>
            <Button onClick={onClose}>Close</Button>
            <Button
              variant="primary"
              disabled={waiting}
              onClick={() => {
                setUse(null);
                setFiles([]);
                setEarlier([]);
              }}
            >
              Do another
            </Button>
          </>
        ) : (
          <>
            <Button onClick={onClose}>Cancel</Button>
            <Button variant="primary" loading={go.isPending} onClick={press}>
              {label}
            </Button>
          </>
        )
      }
    >
      {use ? (
        <Result use={use} door={door} tools={tools} onNext={onNext} />
      ) : (
        <form
          className="space-y-5"
          onSubmit={(e) => {
            e.preventDefault();
            press();
          }}
        >
          {tool.files[1] > 0 ? (
            <Files
              tool={tool}
              files={files}
              set={(f) => {
                setWrong(null);
                setFiles(f);
              }}
              earlier={earlier}
              dropEarlier={(f) => setEarlier(earlier.filter((x) => x !== f))}
            />
          ) : null}
          <OptionsForm
            tool={tool}
            values={values}
            onChange={(v) => {
              setWrong(null);
              setValues(v);
            }}
          />
          {go.isPending ? (
            <p className="text-[13px] text-muted-foreground" aria-live="polite">
              Working on it…
            </p>
          ) : null}
          {wrong ? (
            <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm">
              {wrong}
            </p>
          ) : null}
          {/* Enter in a field starts it, as on any form */}
          <button type="submit" className="sr-only" tabIndex={-1} aria-hidden>
            {label}
          </button>
        </form>
      )}
    </Sheet>
  );
}
