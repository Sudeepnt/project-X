/** Every tool, in its group, with one box to find the one you need. */
import { Search, Wrench } from "lucide-react";
import { useMemo, useState } from "react";
import { useParam } from "@/components/kit";
import { Badge, Card, EmptyState, Input, ScrollX } from "@/components/ui";
import { ToolSheet } from "./tool-sheet";
import type { Catalogue as Data, Door, MadeFile, Tool } from "./types";
import { GROUP_ICON } from "./words";

function matches(tool: Tool, words: string[]): boolean {
  const hay = `${tool.title} ${tool.blurb} ${tool.keywords.join(" ")} ${tool.takes.join(" ")}`.toLowerCase();
  return words.every((w) => hay.includes(w));
}

export function Catalogue({
  data,
  door,
  keeps,
}: {
  data: Data;
  door: Door /** Results are kept, so one tool's file can go to the next. */;
  keeps: boolean;
}) {
  const [typed, setTyped] = useState("");
  const [only, setOnly] = useState("");
  const [openKey, setOpen] = useParam("tool");
  const [start, setStart] = useState<MadeFile | undefined>();
  const words = typed.toLowerCase().split(/\s+/).filter(Boolean);
  const found = useMemo(
    () => data.tools.filter((t) => matches(t, words) && (!only || words.length || t.group === only)),
    [data.tools, words, only],
  );
  const open = data.tools.find((t) => t.key === openKey);
  return (
    <>
      <div className="relative mb-4 max-w-md">
        <Search
          className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
          aria-hidden
        />
        <Input
          type="search"
          aria-label="Find a tool"
          placeholder="What do you need to do? Try “pdf to word” or “qr”"
          className="ps-9"
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
        />
      </div>
      <ScrollX label="Kinds of tool" className="mb-5">
        <div className="flex w-max gap-1.5">
          {[{ key: "", title: "All" }, ...data.groups].map((g) => (
            <button
              key={g.key || "all"}
              type="button"
              aria-pressed={only === g.key && !words.length}
              onClick={() => {
                setTyped("");
                setOnly(g.key);
              }}
              className="h-8 rounded-full border border-border bg-card px-3 text-[13px] font-medium whitespace-nowrap text-foreground/80 transition-colors hover:bg-muted aria-pressed:border-foreground aria-pressed:bg-foreground aria-pressed:text-background pointer-coarse:h-10"
            >
              {g.title}
            </button>
          ))}
        </div>
      </ScrollX>
      {found.length ? null : (
        <Card>
          <EmptyState
            icon={<Wrench aria-hidden />}
            title="No tool by those words"
            body="Try fewer words, or the kind of file: pdf, excel, picture, video. If the tool you need isn't here, tell us and we'll add it."
          />
        </Card>
      )}
      {data.groups.map((g) => {
        const tools = found.filter((t) => t.group === g.key);
        if (!tools.length) return null;
        const Icon = GROUP_ICON[g.key] ?? Wrench;
        return (
          <section key={g.key} aria-labelledby={`tools-${g.key}`} className="mb-7">
            <h2 id={`tools-${g.key}`} className="mb-2.5 flex items-center gap-2 text-sm font-semibold">
              <Icon className="size-4 text-muted-foreground" aria-hidden />
              {g.title}
              <span className="font-normal text-muted-foreground">{tools.length}</span>
            </h2>
            <ul className="grid gap-2.5 sm:grid-cols-2 xl:grid-cols-3">
              {tools.map((t) => (
                <li key={t.key}>
                  <button
                    type="button"
                    disabled={!t.ready}
                    onClick={() => {
                      setStart(undefined);
                      setOpen(t.key);
                    }}
                    className="flex h-full w-full flex-col rounded-xl border border-border bg-card px-4 py-3 text-start shadow-xs transition-colors hover:border-foreground/25 hover:bg-muted/40 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    <span className="flex items-start justify-between gap-2">
                      <span className="text-sm font-medium">{t.title}</span>
                      {t.ready ? null : <Badge>Not set up here yet</Badge>}
                    </span>
                    <span className="mt-1 text-[13px] leading-5 text-muted-foreground">{t.blurb}</span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
      {open?.ready ? (
        <ToolSheet
          key={`${open.key}-${start?.id ?? ""}`}
          tool={open}
          tools={data.tools}
          door={door}
          start={start}
          onClose={() => setOpen(null)}
          onNext={
            keeps
              ? (tool, file) => {
                  setStart(file);
                  setOpen(tool.key);
                }
              : undefined
          }
        />
      ) : null}
    </>
  );
}
