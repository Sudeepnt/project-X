/** Can people, search engines and AI assistants find the business: a score, and the fixes, most useful first. */
import { CircleCheck, CircleDashed } from "lucide-react";
import { Loaded, Section, Stat, Stats } from "@/components/kit";
import { Button, EmptyState } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { gpath, useAction, useApi } from "@/lib/queries";
import { settingsPath, websitePath } from "./links";
import { CopyButton, Go, Out } from "./parts";
import type { Found } from "./types";
import { checkWord } from "./words";

/** Where each fix is made: the business details, or the website. */
function Fix({ bid, check }: { bid: string; check: string }) {
  if (check === "description_set") return <Go to={settingsPath(bid)}>Open business details</Go>;
  const to = websitePath(bid);
  return to ? <Go to={to}>Open your website</Go> : null;
}

export function FoundTab({ bid }: { bid: string }) {
  const path = gpath(bid, "/visibility");
  const found = useApi<Found>(path);
  const look = useAction(() => api.post<Found>(`${path}/audit`), { invalidate: [path], success: "Checked just now" });
  return (
    <Loaded query={found} rows={4}>
      {(f) => {
        const check = (
          <Button
            size="sm"
            variant={f.at ? "secondary" : "primary"}
            loading={look.isPending}
            onClick={() => look.mutate()}
          >
            {f.at ? "Check again" : "Check now"}
          </Button>
        );
        if (!f.at)
          return (
            <Section title="Can people find you?" flush>
              <EmptyState
                title="Not checked yet"
                body="We read your website the way a search engine and an AI assistant do, and tell you what to fix. It takes a few seconds and is free."
                action={check}
              />
            </Section>
          );
        const todo = f.checks.filter((c) => !c.ok);
        const good = f.checks.filter((c) => c.ok);
        return (
          <>
            <Stats>
              <Stat
                label="Your score"
                value={`${f.score ?? 0} of 100`}
                tone={(f.score ?? 0) >= 80 ? "good" : (f.score ?? 0) < 50 ? "critical" : "warning"}
                hint={`Checked ${formatDateTime(f.at)}`}
              />
              <Stat
                label="To fix"
                value={todo.length}
                hint={todo.length ? "Each one takes a few minutes" : "Nothing to do"}
              />
              <Stat label="Already good" value={good.length} />
            </Stats>
            <Section
              title={todo.length ? "What to fix" : "Nothing to fix"}
              subtitle="We also check once a week by ourselves."
              action={check}
            >
              {todo.length ? (
                <ul className="divide-y divide-hairline">
                  {todo.map((c) => (
                    <li key={c.check} className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1 py-3">
                      <div className="flex min-w-0 flex-1 basis-72 items-start gap-3">
                        <CircleDashed className="mt-0.5 size-5 shrink-0 text-warning" aria-hidden />
                        <p className="min-w-0 text-[15px] break-words">{c.fix ?? checkWord(c.check)}</p>
                      </div>
                      <span className="ps-8 text-[14px] sm:ps-0">
                        <Fix bid={bid} check={c.check} />
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-[14px] text-text-2">Every check passed. Keep your website up to date.</p>
              )}
            </Section>
            {good.length ? (
              <Section title="Already good">
                <ul className="grid gap-x-6 gap-y-2 text-[14px] sm:grid-cols-2">
                  {good.map((c) => (
                    <li key={c.check} className="flex items-start gap-2.5">
                      <CircleCheck className="mt-0.5 size-4 shrink-0 text-good" aria-hidden />
                      <span className="min-w-0 break-words">{checkWord(c.check)}</span>
                    </li>
                  ))}
                </ul>
              </Section>
            ) : null}
            {f.files ? <Files files={f.files} /> : null}
          </>
        );
      }}
    </Loaded>
  );
}

function Files({ files }: { files: NonNullable<Found["files"]> }) {
  const rows: [string, string, string][] = [
    ["List of your pages", "For search engines. Give this link to a search engine's site owner tools.", files.pages],
    ["Who may read your site", "Tells search engines and AI assistants they are welcome.", files.rules],
    ["Short summary", "What you do, in the form AI assistants read best.", files.summary],
    ["Facts about you", "Name, website and contact details in a form machines understand.", files.facts],
  ];
  return (
    <details className="mb-5 rounded-[18px] bg-surface p-5 ring-1 ring-hairline">
      <summary className="cursor-pointer text-[15px] font-medium">Files we keep ready for search engines</summary>
      <p className="mt-2 text-[14px] text-text-2">
        They are made from your details and your website, and stay up to date by themselves. You only need them if your
        website person asks.
      </p>
      <ul className="mt-3 divide-y divide-hairline">
        {rows.map(([title, what, url]) => (
          <li key={title} className="flex flex-wrap items-center justify-between gap-3 py-3 text-[14px]">
            <div className="min-w-0 flex-1 basis-64">
              <p className="font-medium">
                <Out href={url}>{title}</Out>
              </p>
              <p className="text-muted">{what}</p>
            </div>
            <CopyButton text={url} label="Copy the link" done="Copied" />
          </li>
        ))}
      </ul>
    </details>
  );
}
