/** Our own engine: is work being done, does mail go out, does the record add up, what ends soon. Staff only. */
import { AlertTriangle, CheckCircle2, XCircle } from "lucide-react";
import { Loaded } from "@/components/kit";
import { Badge, Card, PageHeader } from "@/components/ui";
import { sentence } from "@/lib/format";
import { useApi } from "@/lib/queries";

interface Check {
  key: string;
  title: string;
  state: string;
  says: string;
  what_to_do?: string;
}
interface Health {
  state: string;
  checks: Check[];
}

const STATE: Record<string, { word: string; tone: "good" | "warning" | "critical" }> = {
  good: { word: "Good", tone: "good" },
  warning: { word: "Needs a look", tone: "warning" },
  bad: { word: "Broken", tone: "critical" },
};
const SAYS: Record<string, string> = {
  good: "Everything is running.",
  warning: "Running, and something needs a look before it becomes a problem.",
  bad: "Something is broken. Start with the first one.",
};

function Icon({ state }: { state: string }) {
  if (state === "good") return <CheckCircle2 className="size-5 text-success" aria-hidden />;
  if (state === "bad") return <XCircle className="size-5 text-destructive" aria-hidden />;
  return <AlertTriangle className="size-5 text-warning" aria-hidden />;
}

export function Page() {
  const health = useApi<Health>("/api/v1/platform/health", { refetchInterval: 60_000 });
  return (
    <div>
      <PageHeader title="Is it all running" subtitle="Our own engine, checked every minute while this page is open." />
      <Loaded query={health}>
        {(h) => (
          <Card>
            <p className="px-5 pt-5 text-[16px] font-medium">{SAYS[h.state] ?? sentence(h.state)}</p>
            <ul className="mt-3 divide-y divide-border pb-2">
              {h.checks.map((c) => {
                const s = STATE[c.state] ?? { word: sentence(c.state), tone: "warning" as const };
                return (
                  <li key={c.key} className="flex items-start gap-3 px-5 py-3.5">
                    <Icon state={c.state} />
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium">{c.title}</p>
                      <p className="text-sm break-words text-foreground/80">{c.says}</p>
                      {c.what_to_do && c.state !== "good" ? (
                        <p className="mt-1 text-[13px] break-words text-muted-foreground">{c.what_to_do}</p>
                      ) : null}
                    </div>
                    <Badge tone={s.tone}>{s.word}</Badge>
                  </li>
                );
              })}
            </ul>
          </Card>
        )}
      </Loaded>
    </div>
  );
}
