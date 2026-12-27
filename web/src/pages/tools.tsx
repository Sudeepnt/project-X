/** Tools: connect the apps the business already runs on, and say how far the AI may go in each. */
import { useNavigate, useSearch } from "@tanstack/react-router";
import { Blocks, Check, Search } from "lucide-react";
import { type FormEvent, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { Badge, Button, Card, EmptyState, Field, Input, PageHeader, Select, Sheet } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { ApiError, api } from "@/lib/api";
import { sentence, timeAgo } from "@/lib/format";
import { bpath, useAction, useApi, useBid } from "@/lib/queries";
import { LoadError, Loading } from "./system";

interface Connection {
  id: string;
  app: string;
  account: string | null;
  status: string;
  ai_access: "off" | "read" | "write";
  last_used_at: string | null;
  last_error: string | null;
}
interface AppInfo {
  key: string;
  title: string;
  category: string;
  description: string;
  provider: string | null;
  fields: { name: string; label: string; secret: boolean; required: boolean; hint: string }[];
  ai_actions: { key: string; title: string; kind: "read" | "write" }[];
  connections: Connection[];
  ways_to_connect: ("oauth" | "mcp" | "keys" | "api" | "bridge")[];
  mcp_url: string | null;
  generic_api: boolean;
}
type Started = { connect: string; url?: string; how?: string };

const HOW: Record<string, string> = {
  oauth: "one click",
  mcp: "one click",
  keys: "with a key",
  api: "with its API description",
  bridge: "through Zapier or Make",
};
const ACCESS = [
  ["off", "The AI can't use it"],
  ["read", "The AI can read"],
  ["write", "Read, and ask before changing"],
] as const;
const WORDS: Record<string, string> = { crm: "Customers (CRM)", hr: "People (HR)", ai: "AI", dev: "Developers" };
const kind = (c: string) => WORDS[c] ?? sentence(c);

function ConnectedRow({ bid, app, c }: { bid: string; app: AppInfo; c: Connection }) {
  const again = { invalidate: [bpath(bid, "/apps")] };
  const access = useAction((v: string) => api.patch(bpath(bid, `/apps/connections/${c.id}`), { ai_access: v }), {
    ...again,
    success: "Saved",
  });
  const drop = useAction(() => api.delete(bpath(bid, `/apps/connections/${c.id}`)), {
    ...again,
    success: `${app.title} disconnected`,
  });
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3.5">
      <span className="min-w-0 flex-1 basis-48">
        <span className="flex items-center gap-2 text-sm font-medium">
          {app.title}
          {c.status !== "connected" ? <Badge tone="critical">Needs reconnecting</Badge> : null}
        </span>
        <span className="block truncate text-[13px] text-muted-foreground">
          {c.last_error ??
            [c.account, c.last_used_at ? `used ${timeAgo(c.last_used_at)}` : "not used yet"].filter(Boolean).join(", ")}
        </span>
      </span>
      <Select
        aria-label={`What the AI may do in ${app.title}`}
        className="h-9 w-auto text-sm"
        value={c.ai_access}
        disabled={access.isPending}
        onChange={(e) => access.mutate(e.target.value)}
      >
        {ACCESS.map(([v, l]) => (
          <option key={v} value={v}>
            {l}
          </option>
        ))}
      </Select>
      <Button
        variant="ghost"
        size="sm"
        loading={drop.isPending}
        onClick={async () => {
          const sure = await ask({
            title: `Disconnect ${app.title}?`,
            body: "The AI stops using it at once. Nothing in the app itself is changed.",
            confirmLabel: "Disconnect",
            destructive: true,
          });
          if (sure) drop.mutate();
        }}
      >
        Disconnect
      </Button>
    </li>
  );
}

function ConnectSheet({ bid, app, onClose }: { bid: string; app: AppInfo | null; onClose: () => void }) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [ownApp, setOwnApp] = useState(false);
  // biome-ignore lint/correctness/useExhaustiveDependencies: a different app starts with an empty form
  useEffect(() => {
    setValues({});
    setOwnApp(false);
  }, [app?.key]);
  const set = (k: string) => (e: { target: { value: string } }) => setValues({ ...values, [k]: e.target.value });
  const done = { invalidate: [bpath(bid, "/apps")], success: "Connected", onSuccess: onClose };
  const start = useAction(
    async (body: object) => {
      try {
        return await api.post<Started>(bpath(bid, `/apps/${app?.key}/connect`), body);
      } catch (e) {
        // One click needs the platform's own sign-in app with that provider; until it has one, use your own.
        if (e instanceof ApiError && e.code === "oauth_client_missing") {
          setOwnApp(true);
          return { connect: "own" };
        }
        throw e;
      }
    },
    {
      invalidate: [bpath(bid, "/apps")],
      onSuccess: (r) => {
        if (r.url) window.location.assign(r.url);
        else if (r.connect === "done") {
          toast.success("Connected");
          onClose();
        }
      },
    },
  );
  const keys = useAction(() => api.put(bpath(bid, `/apps/${app?.key}/keys`), { values }), done);
  const own = useAction(
    () =>
      api.put(bpath(bid, `/apps/oauth-clients/${app?.provider}`), {
        client_id: values.client_id,
        client_secret: values.client_secret,
      }),
    { onSuccess: () => start.mutate({ via: "oauth" }) },
  );
  const described = useAction(
    () =>
      api.put(bpath(bid, `/apps/${app?.key}/api`), {
        spec_url: values.spec_url,
        base_url: values.base_url || null,
        secrets: { token: values.token },
      }),
    done,
  );
  if (!app) return null;
  const ways = app.ways_to_connect;
  const submit = (run: () => void) => (e: FormEvent) => {
    e.preventDefault();
    run();
  };
  const paste = ways.includes("mcp") && !app.mcp_url;
  return (
    <Sheet open onOpenChange={(o) => !o && onClose()} title={app.title} subtitle={app.description}>
      <div className="space-y-6">
        {app.connections.length ? (
          <p className="flex items-center gap-2 rounded-xl bg-success/10 px-3.5 py-2.5 text-sm">
            <Check className="size-4 text-success" /> Connected
            {app.connections[0]?.account ? ` as ${app.connections[0].account}` : ""}
          </p>
        ) : null}
        <div>
          <h3 className="mb-2 text-[13px] font-semibold text-foreground/80">What the AI can do there</h3>
          <ul className="space-y-1.5 text-sm">
            {app.ai_actions.map((a) => (
              <li key={a.key} className="flex items-center justify-between gap-3">
                {a.title}
                <span className="text-xs text-muted-foreground">
                  {a.kind === "write" ? "asks you first" : "straight away"}
                </span>
              </li>
            ))}
            {app.generic_api || ways.includes("mcp") || ways.includes("api") ? (
              <li className="text-foreground/80">
                {app.ai_actions.length ? "And look" : "Look"} things up there when you ask. Anything that changes data
                waits for your yes.
              </li>
            ) : ways.includes("bridge") ? (
              <li className="text-foreground/80">Whatever you've set up for it in Zapier, Make, Pipedream or n8n.</li>
            ) : null}
          </ul>
        </div>

        {ownApp && app.provider ? (
          <form onSubmit={submit(() => own.mutate())} className="space-y-3">
            <p className="text-sm text-foreground/80">
              One-click {app.title} isn't switched on here yet. You can connect with your own {sentence(app.provider)}{" "}
              app: create one in its developer settings with this return address, then paste its two values.
            </p>
            <code className="block rounded-lg bg-muted px-3 py-2 text-xs break-all">
              {window.location.origin}/oauth/apps/callback
            </code>
            <Field label="Client ID">
              {(id) => <Input id={id} required value={values.client_id ?? ""} onChange={set("client_id")} />}
            </Field>
            <Field label="Client secret">
              {(id) => (
                <Input
                  id={id}
                  required
                  type="password"
                  autoComplete="off"
                  value={values.client_secret ?? ""}
                  onChange={set("client_secret")}
                />
              )}
            </Field>
            <Button type="submit" variant="primary" loading={own.isPending || start.isPending}>
              Save and connect
            </Button>
          </form>
        ) : ways.includes("oauth") ? (
          <div>
            <Button variant="primary" loading={start.isPending} onClick={() => start.mutate({ via: "oauth" })}>
              Connect {app.title}
            </Button>
            <p className="mt-2 text-[13px] text-muted-foreground">
              You'll sign in at {app.title} and choose what to share.
            </p>
          </div>
        ) : app.mcp_url ? (
          <div>
            <Button variant="primary" loading={start.isPending} onClick={() => start.mutate({ via: "mcp" })}>
              Connect {app.title}
            </Button>
            <p className="mt-2 text-[13px] text-muted-foreground">
              You'll sign in at {app.title} and choose what to share.
            </p>
          </div>
        ) : paste ? (
          <form
            onSubmit={submit(() => start.mutate({ via: "mcp", url: values.url, token: values.token || null }))}
            className="space-y-3"
          >
            <Field
              label="Its MCP address"
              hint={
                app.key === "custom_mcp"
                  ? "Starts with https://"
                  : `Copy it from your ${app.title.split(" (")[0]} account.`
              }
            >
              {(id) => (
                <Input
                  id={id}
                  type="url"
                  required
                  placeholder="https://"
                  value={values.url ?? ""}
                  onChange={set("url")}
                />
              )}
            </Field>
            <Field label="Token, if it needs one">
              {(id) => (
                <Input id={id} type="password" autoComplete="off" value={values.token ?? ""} onChange={set("token")} />
              )}
            </Field>
            <Button type="submit" variant="primary" loading={start.isPending}>
              Connect
            </Button>
          </form>
        ) : ways.includes("keys") ? (
          <form onSubmit={submit(() => keys.mutate())} className="space-y-3">
            {app.fields.map((f) => (
              <Field key={f.name} label={f.label} hint={f.hint || undefined}>
                {(id) => (
                  <Input
                    id={id}
                    required={f.required}
                    type={f.secret ? "password" : "text"}
                    autoComplete="off"
                    value={values[f.name] ?? ""}
                    onChange={set(f.name)}
                  />
                )}
              </Field>
            ))}
            <Button type="submit" variant="primary" loading={keys.isPending}>
              Connect {app.title}
            </Button>
            <p className="text-[13px] text-muted-foreground">
              Keys are locked away as soon as you save. Nobody can read them back, including you.
            </p>
          </form>
        ) : ways.includes("api") ? (
          <form onSubmit={submit(() => described.mutate())} className="space-y-3">
            <Field label="Address of its OpenAPI or Swagger description">
              {(id) => (
                <Input
                  id={id}
                  type="url"
                  required
                  placeholder="https://"
                  value={values.spec_url ?? ""}
                  onChange={set("spec_url")}
                />
              )}
            </Field>
            <Field label="The API's own address" hint="Only if the description doesn't say">
              {(id) => (
                <Input
                  id={id}
                  type="url"
                  placeholder="https://"
                  value={values.base_url ?? ""}
                  onChange={set("base_url")}
                />
              )}
            </Field>
            <Field label="Key or token">
              {(id) => (
                <Input id={id} type="password" autoComplete="off" value={values.token ?? ""} onChange={set("token")} />
              )}
            </Field>
            <Button type="submit" variant="primary" loading={described.isPending}>
              Connect
            </Button>
          </form>
        ) : (
          <p className="text-sm text-foreground/80">
            {app.title} has no way in of its own. Connect Zapier, Make, Pipedream or n8n once, set {app.title} up there,
            and the AI can use it through that.
          </p>
        )}
      </div>
    </Sheet>
  );
}

export function Tools() {
  const bid = useBid();
  const navigate = useNavigate();
  const search = useSearch({ strict: false }) as { connected?: string; error?: string };
  const { data, error, refetch } = useApi<{ categories: string[]; items: AppInfo[]; connected: number }>(
    bpath(bid, "/apps"),
  );
  const [text, setText] = useState("");
  const [category, setCategory] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  // Back from signing in at the other app.
  useEffect(() => {
    if (!search.connected && !search.error) return;
    const once = { id: "back-from-app" }; // said once, however often the page redraws
    if (search.connected) toast.success("Connected", once);
    else
      toast.error(
        search.error === "denied"
          ? "Nothing was connected: the sign-in was cancelled."
          : search.error === "expired"
            ? "That took too long. Try connecting again."
            : "It couldn't be connected. Try again.",
        once,
      );
    navigate({ to: `/b/${bid}/tools` as string, replace: true });
  }, [search.connected, search.error, bid, navigate]);

  const typed = text.trim().toLowerCase();
  const shown = useMemo(
    () =>
      (data?.items ?? []).filter(
        (a) =>
          (!category || a.category === category) &&
          (!typed || a.title.toLowerCase().includes(typed) || a.description.toLowerCase().includes(typed)),
      ),
    [data, category, typed],
  );
  const connected = (data?.items ?? []).filter((a) => a.connections.length);
  const current = data?.items.find((a) => a.key === open) ?? null;
  const used = new Set(data?.items.map((a) => a.category));

  return (
    <div>
      <PageHeader
        title="Tools"
        subtitle="Connect what your business already runs on. The AI reads from it straight away; anything that changes data asks you first."
      />
      {error ? (
        <LoadError error={error} retry={refetch} />
      ) : !data ? (
        <Loading />
      ) : (
        <div className="space-y-6">
          {connected.length ? (
            <Card className="overflow-hidden">
              <h2 className="px-5 pt-5 pb-1 text-[17px] font-semibold tracking-[-0.02em]">Connected</h2>
              <ul className="divide-y divide-border">
                {connected.flatMap((a) =>
                  a.connections.map((c) => <ConnectedRow key={c.id} bid={bid} app={a} c={c} />),
                )}
              </ul>
            </Card>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <div className="relative min-w-56 flex-1">
              <Search className="pointer-events-none absolute top-3 left-3 size-4 text-muted-foreground" />
              <Input
                aria-label="Find a tool"
                className="pl-9"
                placeholder={`Search ${data.items.length} tools`}
                value={text}
                onChange={(e) => setText(e.target.value)}
              />
            </div>
            <Select
              aria-label="Kind of tool"
              className="w-auto"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            >
              <option value="">Every kind</option>
              {data.categories
                .filter((c) => used.has(c))
                .map((c) => (
                  <option key={c} value={c}>
                    {kind(c)}
                  </option>
                ))}
            </Select>
          </div>
          {shown.length ? (
            <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {shown.map((a) => (
                <li key={a.key}>
                  <button
                    type="button"
                    onClick={() => setOpen(a.key)}
                    className="flex h-full w-full flex-col rounded-2xl bg-card p-4 text-left shadow-xs ring-1 ring-border transition-shadow hover:shadow-md"
                  >
                    <span className="flex items-start justify-between gap-2">
                      <span className="text-sm font-medium">{a.title}</span>
                      {a.connections.length ? <Badge tone="good">Connected</Badge> : null}
                    </span>
                    <span className="mt-1 line-clamp-2 flex-1 text-[13px] text-foreground/80">{a.description}</span>
                    <span className="mt-3 text-xs text-muted-foreground">
                      {kind(a.category)}, {HOW[a.ways_to_connect[0] ?? "bridge"]}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <Card>
              <EmptyState
                icon={<Blocks className="size-6" />}
                title="No tool by that name"
                body="Anything with an API can still be connected: look for “Any API” or “Any MCP server”."
                action={
                  <Button
                    onClick={() => {
                      setText("any");
                      setCategory("");
                    }}
                  >
                    Show those
                  </Button>
                }
              />
            </Card>
          )}
        </div>
      )}
      <ConnectSheet bid={bid} app={current} onClose={() => setOpen(null)} />
    </div>
  );
}
