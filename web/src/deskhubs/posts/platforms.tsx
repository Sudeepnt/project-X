/** Staff only: which platforms clients can connect today, and exactly what is missing for the others. */
import { Copy, ExternalLink } from "lucide-react";
import { toast } from "sonner";
import { Loaded, Section } from "@/components/kit";
import { Badge, PlatformMark } from "@/components/ui";
import { useApi } from "@/lib/queries";
import { type PlatformSetup, POSTS } from "./api";

function state(p: PlatformSetup): { word: string; tone: "good" | "warning" | "neutral"; says: string } {
  if (p.how === "by_hand")
    return { word: "By hand", tone: "neutral", says: "Nobody may post there by machine. We prepare it, they post it." };
  if (p.how === "their_key")
    return { word: "Open", tone: "good", says: "Clients connect with a key from their own account. We need nothing." };
  return p.ready
    ? { word: "Open", tone: "good", says: "Clients connect with one click." }
    : { word: "Our app is missing", tone: "warning", says: "Make our app there once, then set these on the server." };
}

function CopyLine({ text }: { text: string }) {
  return (
    <span className="flex items-center gap-1.5">
      <code className="min-w-0 rounded-md bg-muted px-2 py-1 font-mono text-xs break-all">{text}</code>
      <button
        type="button"
        aria-label={`Copy ${text}`}
        className="rounded-full p-1.5 text-muted-foreground hover:text-link"
        onClick={() =>
          navigator.clipboard.writeText(text).then(
            () => toast.success("Copied"),
            () => toast.error("Your browser didn't let us copy."),
          )
        }
      >
        <Copy className="size-3.5" />
      </button>
    </span>
  );
}

export function Platforms() {
  const q = useApi<{ items: PlatformSetup[]; public: boolean }>(`${POSTS}/platforms`);
  return (
    <Loaded query={q}>
      {(d) => {
        const missing = d.items.filter((p) => !p.ready);
        const rows = [...missing, ...d.items.filter((p) => p.ready)];
        return (
          <Section
            title={missing.length ? `${missing.length} platforms still need our app` : "Every platform is open"}
            subtitle="Clients can already post by hand to all of them. One click needs our own app at each platform."
            flush
          >
            {d.public ? null : (
              <p className="mx-5 mb-4 rounded-xl bg-warning/12 px-4 py-3 text-[13px]">
                This server has no public address yet. Platforms only send people back to an address that starts with
                https, so do that first.
              </p>
            )}
            <ul className="divide-y divide-border">
              {rows.map((p) => {
                const s = state(p);
                return (
                  <li key={p.key} className="px-5 py-4">
                    <div className="flex flex-wrap items-center gap-2.5">
                      <PlatformMark platform={p.key} size={24} />
                      <h3 className="text-sm font-semibold">{p.label}</h3>
                      <Badge tone={s.tone}>{s.word}</Badge>
                      {p.made_at && !p.ready ? (
                        <a
                          href={p.made_at}
                          target="_blank"
                          rel="noreferrer"
                          className="ms-auto inline-flex items-center gap-1 text-[13px] text-link hover:underline"
                        >
                          Make the app there <ExternalLink className="size-3.5" />
                        </a>
                      ) : null}
                    </div>
                    <p className="mt-1.5 text-[13px] text-foreground/80">{s.says}</p>
                    {!p.ready ? (
                      <dl className="mt-3 grid gap-3 text-[13px] lg:grid-cols-2">
                        <div className="min-w-0">
                          <dt className="mb-1 text-muted-foreground">Settings on the server</dt>
                          <dd className="space-y-1.5">
                            {p.settings.map((k) => (
                              <CopyLine key={k} text={k} />
                            ))}
                          </dd>
                        </div>
                        {p.address ? (
                          <div className="min-w-0">
                            <dt className="mb-1 text-muted-foreground">Address to give them for coming back</dt>
                            <dd>
                              <CopyLine text={p.address} />
                            </dd>
                          </div>
                        ) : null}
                      </dl>
                    ) : null}
                    {p.their_rules ? (
                      <details className="mt-2.5 text-[13px] text-muted-foreground">
                        <summary className="cursor-pointer select-none hover:text-foreground">
                          What they ask of us
                        </summary>
                        <p className="mt-1.5">{p.their_rules}</p>
                      </details>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          </Section>
        );
      }}
    </Loaded>
  );
}
