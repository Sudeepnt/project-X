import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import { Bot, FlaskConical, KeyRound, Link2, MoreHorizontal, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { postState } from "@/components/posts/words";
import {
  Badge,
  Button,
  Card,
  Dialog,
  DialogContent,
  EmptyState,
  Field,
  Input,
  PageHeader,
  PlatformMark,
  Segmented,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api, errorMessage } from "@/lib/api";
import { formatCompact, formatDateTime, formatNumber } from "@/lib/format";
import { Link, useNavigate, useSearch } from "@/lib/nav";
import { gpath, useAction, useApi, useBid } from "@/lib/queries";
import type { Account, PlatformInfo, Post } from "@/lib/types";
import { LoadError, Loading } from "./system";

const OAUTH_ERRORS: Record<string, string> = {
  denied: "The connection was cancelled on the platform.",
  expired: "The connection took too long. Please try again.",
  mismatch: "That connection link wasn't started from this browser. Please try again.",
  connect_failed: "The platform didn't accept the connection. Check the account's permissions and try again.",
  unknown_business: "That business no longer exists.",
};

const TOKEN_FIELDS: Record<
  string,
  {
    credentials: { key: string; label: string; hint?: string }[];
    settings: { key: string; label: string; hint?: string }[];
  }
> = {
  bluesky: {
    credentials: [
      { key: "handle", label: "Your Bluesky name", hint: "Like yourshop.bsky.social" },
      {
        key: "app_password",
        label: "App password",
        hint: "In Bluesky: Settings, Privacy and security, App passwords. Make one for us. It is not your own password.",
      },
    ],
    settings: [],
  },
  telegram: {
    credentials: [
      { key: "bot_token", label: "Bot token", hint: "From @BotFather. Add the bot as an admin of your channel." },
    ],
    settings: [{ key: "chat_id", label: "Channel", hint: "@yourchannel or the numeric chat id." }],
  },
  whatsapp: {
    credentials: [
      {
        key: "access_token",
        label: "Access token",
        hint: "A permanent system-user token from Meta Business settings.",
      },
    ],
    settings: [
      { key: "phone_number_id", label: "Phone number ID", hint: "WhatsApp Manager → Phone numbers (digits only)." },
    ],
  },
  discord: {
    credentials: [
      {
        key: "webhook_url",
        label: "Address to post to",
        hint: "In Discord: channel settings, Integrations, Webhooks, then Copy webhook URL.",
      },
    ],
    settings: [],
  },
};

/** The rule each platform sets, in a few words. */
const POSTING: Record<string, string> = {
  review_required: "They check our app before it can post",
  unaudited_private: "Private until they approve our app",
  manual_only: "You post, we prepare",
};

function TokenDialog({ bid, platform, onClose }: { bid: string; platform: PlatformInfo | null; onClose: () => void }) {
  const [values, setValues] = useState<Record<string, string>>({});
  // biome-ignore lint/correctness/useExhaustiveDependencies: deliberately resets local state when the selection changes
  useEffect(() => setValues({}), [platform]);
  const fields = platform ? TOKEN_FIELDS[platform.key] : undefined;
  const ready = [...(fields?.credentials ?? []), ...(fields?.settings ?? [])].every((f) => values[f.key]?.trim());
  const connect = useAction(
    () =>
      api.post(gpath(bid, "/channels/token"), {
        platform: platform?.key,
        credentials: Object.fromEntries((fields?.credentials ?? []).map((f) => [f.key, (values[f.key] ?? "").trim()])),
        settings: Object.fromEntries((fields?.settings ?? []).map((f) => [f.key, (values[f.key] ?? "").trim()])),
      }),
    { invalidate: [gpath(bid, "/channels")], success: `${platform?.label} connected`, onSuccess: onClose },
  );
  return (
    <Dialog open={!!platform} onOpenChange={(o) => !o && onClose()}>
      {platform && fields ? (
        <DialogContent
          title={`Connect ${platform.label}`}
          description="We lock this away and never show it again. You can disconnect at any time."
        >
          <div className="space-y-4">
            {[...fields.credentials, ...fields.settings].map((f) => (
              <Field key={f.key} label={f.label} hint={f.hint}>
                {(id) => (
                  <Input
                    id={id}
                    autoComplete="off"
                    type={/token|password/.test(f.key) ? "password" : "text"}
                    value={values[f.key] ?? ""}
                    onChange={(e) => setValues({ ...values, [f.key]: e.target.value })}
                  />
                )}
              </Field>
            ))}
            <div className="flex justify-end">
              <Button variant="primary" loading={connect.isPending} disabled={!ready} onClick={() => connect.mutate()}>
                Connect
              </Button>
            </div>
          </div>
        </DialogContent>
      ) : null}
    </Dialog>
  );
}

function AccountRow({ bid, a, p, onAgain }: { bid: string; a: Account; p: PlatformInfo; onAgain?: () => void }) {
  const practice = a.status === "practice";
  const inv = { invalidate: [gpath(bid, "/channels")] };
  const remove = useAction(() => api.delete(gpath(bid, `/channels/accounts/${a.id}`)), {
    ...inv,
    success: practice ? "Removed" : "Disconnected",
  });
  const main = useAction(() => api.post(gpath(bid, `/channels/accounts/${a.id}/main`)), {
    ...inv,
    success: `New ${p.label} posts go to ${a.name}`,
  });
  const several = p.accounts.filter((x) => (x.status === "practice") === practice).length > 1;
  const canBeMain = several && a.id !== p.posts_to && a.status !== "expired";
  return (
    <li className="py-2.5">
      <div className="flex items-center gap-3">
        <div className="flex size-8 shrink-0 items-center justify-center rounded-full bg-fill text-[12px] font-semibold">
          {a.name.slice(0, 1)}
        </div>
        <div className="min-w-0 flex-1">
          <div className="truncate text-[13px] font-medium">
            {a.name}
            {a.handle ? <span className="font-normal text-muted"> @{a.handle}</span> : null}
          </div>
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[12px] text-muted">
            {practice ? <Badge tone="accent">Pretend account</Badge> : null}
            {a.status === "expired" ? <Badge tone="critical">Connect it again</Badge> : null}
            {several && a.id === p.posts_to ? <Badge tone="good">Posts go here</Badge> : null}
            {a.followers != null ? <span>{formatCompact(a.followers)} followers</span> : null}
          </div>
        </div>
        <DropdownMenu.Root>
          <DropdownMenu.Trigger
            className="rounded-[8px] p-1.5 text-muted hover:bg-fill-2"
            aria-label={`Options for ${a.name}`}
          >
            <MoreHorizontal className="size-4" />
          </DropdownMenu.Trigger>
          <DropdownMenu.Portal>
            <DropdownMenu.Content
              align="end"
              className="z-50 min-w-44 rounded-[12px] bg-elevated p-1.5 shadow-[var(--shadow-lg)] ring-1 ring-hairline"
            >
              {canBeMain ? (
                <DropdownMenu.Item
                  onSelect={() => main.mutate()}
                  className="cursor-default rounded-[8px] px-2.5 py-2 text-[14px] outline-none data-[highlighted]:bg-fill-2"
                >
                  Send posts here
                </DropdownMenu.Item>
              ) : null}
              <DropdownMenu.Item
                onSelect={async () =>
                  (practice ||
                    (await ask({
                      title: `Disconnect ${a.name}?`,
                      body: "Posts that wait to go out there won't go out.",
                      confirmLabel: "Disconnect",
                      destructive: true,
                    }))) &&
                  remove.mutate()
                }
                className="cursor-default rounded-[8px] px-2.5 py-2 text-[14px] text-critical outline-none data-[highlighted]:bg-fill-2"
              >
                {practice ? "Remove" : "Disconnect"}
              </DropdownMenu.Item>
            </DropdownMenu.Content>
          </DropdownMenu.Portal>
        </DropdownMenu.Root>
      </div>
      {a.last_error || a.status === "expired" ? (
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-[12px] bg-fill-2 px-3 py-2 text-[12.5px]">
          <span className="min-w-0 break-words text-critical">
            {a.last_error || "Its login ran out. Posts wait until you connect it again."}
          </span>
          {a.status === "expired" && onAgain ? (
            <Button size="sm" variant="primary" onClick={onAgain}>
              Connect again
            </Button>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

function PlatformCard({
  bid,
  p,
  practice,
  onToken,
}: {
  bid: string;
  p: PlatformInfo;
  practice: boolean;
  onToken: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const addPractice = useAction(
    () => api.post(gpath(bid, "/channels/practice"), { platform: p.key, followers: 1000 }),
    { invalidate: [gpath(bid, "/channels")], success: `Practice ${p.label} added` },
  );
  const oauth = async () => {
    setBusy(true);
    try {
      const { url } = await api.get<{ url: string }>(gpath(bid, `/channels/oauth/${p.key}/start`));
      window.location.assign(url);
    } catch (e) {
      toast.error(errorMessage(e));
      setBusy(false);
    }
  };
  const [botBusy, setBotBusy] = useState(false);
  const addBot = async () => {
    setBotBusy(true);
    try {
      const { url } = await api.get<{ url: string }>(gpath(bid, "/discord/install"));
      window.location.assign(url);
    } catch (e) {
      toast.error(errorMessage(e));
      setBotBusy(false);
    }
  };
  const real = p.accounts.filter((a) => a.status !== "practice");
  const byForm = !!TOKEN_FIELDS[p.key];
  // Our own app has to exist and be accepted there before anyone can connect with one click.
  const waiting = p.oauth && !p.app_configured && !byForm;
  const start = p.oauth && p.app_configured ? oauth : byForm ? onToken : undefined;
  return (
    <Card className="flex flex-col p-5">
      <div className="flex items-start gap-3">
        <PlatformMark platform={p.key} size={36} />
        <div className="min-w-0 flex-1">
          <h2 className="text-[16px] font-semibold">{p.label}</h2>
          <p className="line-clamp-2 text-[12px] text-muted">{p.best_for}</p>
        </div>
        {waiting && !real.length ? (
          <Badge tone="neutral">Not open yet</Badge>
        ) : p.api_posting === "manual_only" ? (
          <Badge tone="neutral">You post, we prepare</Badge>
        ) : null}
      </div>
      {p.accounts.length ? (
        <ul className="mt-3 divide-y divide-[var(--hairline)]">
          {p.accounts.map((a) => (
            <AccountRow key={a.id} bid={bid} a={a} p={p} onAgain={start} />
          ))}
        </ul>
      ) : null}
      {waiting && !real.length ? (
        <p className="mt-3 text-[13px] text-text-2">
          We can't post to {p.label} for you yet. Until we can, we get your posts ready and you post them there.
        </p>
      ) : null}
      <div className="mt-auto flex flex-wrap gap-2 pt-4">
        {start ? (
          <Button
            size="sm"
            variant={real.length ? "secondary" : "primary"}
            icon={byForm ? <KeyRound className="size-3.5" /> : <Link2 className="size-3.5" />}
            onClick={start}
            loading={busy}
          >
            {p.key === "discord" ? "For announcements" : real.length ? "Connect another" : "Connect"}
          </Button>
        ) : null}
        {practice && !p.accounts.length ? (
          <Button
            size="sm"
            icon={<FlaskConical className="size-3.5" />}
            onClick={() => addPractice.mutate()}
            loading={addPractice.isPending}
          >
            Try a pretend one
          </Button>
        ) : null}
        {p.key === "discord" ? (
          <Button size="sm" icon={<Bot className="size-3.5" />} onClick={addBot} loading={botBusy}>
            Add community bot
          </Button>
        ) : null}
      </div>
      {p.key === "discord" || p.approval_notes || POSTING[p.api_posting] ? (
        <details className="mt-3 text-[12.5px] text-muted">
          <summary className="cursor-pointer select-none hover:text-text">Good to know</summary>
          {POSTING[p.api_posting] ? <p className="mt-1.5">{POSTING[p.api_posting]}.</p> : null}
          {p.key === "discord" ? (
            <p className="mt-1.5">
              The bot answers <span className="font-mono">/ask</span> in your brand voice (anything tricky comes to your
              inbox), signs people up with <span className="font-mono">/subscribe</span>, and shares{" "}
              <span className="font-mono">/latest</span> posts.
            </p>
          ) : null}
          {p.approval_notes ? <p className="mt-1.5">{p.approval_notes}</p> : null}
        </details>
      ) : null}
    </Card>
  );
}

const QUEUE: { value: string; label: string; query: string }[] = [
  { value: "queued", label: "Waiting", query: "&status_filter=queued,publishing" },
  { value: "failed", label: "Failed", query: "&status_filter=failed" },
  { value: "published", label: "Posted", query: "&status_filter=published" },
  { value: "by_hand", label: "By you", query: "&by_hand=true" },
  { value: "all", label: "All", query: "" },
];

function Queue({ bid }: { bid: string }) {
  const [view, setView] = useState("queued");
  const { data, isLoading, error } = useApi<{ items: Post[] }>(
    gpath(bid, `/posts?limit=100${QUEUE.find((v) => v.value === view)?.query ?? ""}`),
    { refetchInterval: 20_000 },
  );
  return (
    <div>
      <div className="mb-4 max-w-full overflow-x-auto">
        <Segmented
          size="sm"
          value={view}
          onChange={setView}
          options={QUEUE.map(({ value, label }) => ({ value, label }))}
        />
      </div>
      {isLoading ? (
        <Loading />
      ) : error ? (
        <LoadError error={error} />
      ) : !data?.items.length ? (
        <Card>
          <EmptyState title="Nothing here" body="Posts you said yes to wait here until their time." />
        </Card>
      ) : (
        <Card className="divide-y divide-[var(--hairline)] overflow-hidden">
          {data.items.map((p) => {
            const s = postState(p);
            const numbers = Object.keys(p.metrics).length > 0;
            return (
              <Link
                key={p.id}
                to={`/b/${bid}/content` as never}
                search={{ item: p.content_id } as never}
                className="flex items-center gap-3 px-4 py-3 hover:bg-fill-2 sm:px-5"
              >
                <PlatformMark platform={p.platform} size={22} />
                <span className="min-w-0 flex-1">
                  <span dir="auto" className="block truncate text-[14px] font-medium">
                    {p.title}
                  </span>
                  <span className="block text-[12.5px] text-muted tabular">
                    {formatDateTime(p.published_at ?? p.scheduled_at)}
                    {numbers
                      ? ` · seen by ${formatNumber(p.metrics.reach ?? 0)} · ${formatNumber(p.metrics.clicks ?? 0)} clicks`
                      : ""}
                  </span>
                  {p.status === "failed" && p.last_error ? (
                    <span className="block text-[12.5px] break-words text-critical">{p.last_error}</span>
                  ) : null}
                </span>
                <Badge tone={s.tone}>{s.word}</Badge>
              </Link>
            );
          })}
        </Card>
      )}
    </div>
  );
}

export function Channels() {
  const bid = useBid();
  const search = useSearch({ strict: false }) as { tab?: string; error?: string; connected?: string };
  const navigate = useNavigate();
  const { data, isLoading, error, refetch } = useApi<{ platforms: PlatformInfo[]; practice_mode: boolean }>(
    gpath(bid, "/channels"),
  );
  const [token, setToken] = useState<PlatformInfo | null>(null);
  const sync = useAction(() => api.post(gpath(bid, "/channels/sync-metrics")), {
    invalidate: [gpath(bid, "/posts"), gpath(bid, "/analytics")],
    success: "Getting the latest numbers",
  });
  useEffect(() => {
    if (search.error) toast.error(OAUTH_ERRORS[search.error] ?? "The connection didn't work. Please try again.");
    if (search.connected) toast.success("Connected");
    if (search.error || search.connected) navigate({ to: ".", search: { tab: search.tab } as never, replace: true });
  }, [search.error, search.connected, search.tab, navigate]);

  const tab = search.tab ?? "accounts";
  const connected = data?.platforms.filter((p) => p.accounts.length) ?? [];
  const live = data?.platforms.filter((p) => p.accounts.some((a) => a.status !== "practice")) ?? [];
  const others = data?.platforms.filter((p) => !p.accounts.length) ?? [];
  return (
    <div>
      <PageHeader
        title="Channels"
        subtitle="The accounts you post from. We keep to each platform's rules and limits."
        actions={
          <Button icon={<RefreshCw className="size-4" />} onClick={() => sync.mutate()} loading={sync.isPending}>
            Get the numbers now
          </Button>
        }
      />
      <Tabs value={tab} onValueChange={(v) => navigate({ to: ".", search: { tab: v } as never })}>
        <TabsList>
          <TabsTrigger value="accounts">Accounts</TabsTrigger>
          <TabsTrigger value="queue">What goes out</TabsTrigger>
        </TabsList>
        <TabsContent value="accounts">
          {isLoading ? (
            <Loading />
          ) : error ? (
            <LoadError error={error} retry={refetch} />
          ) : (
            <div className="space-y-8">
              {data!.practice_mode ? (
                <div className="flex gap-3 rounded-[16px] bg-accent-soft p-4 text-[14px]">
                  <FlaskConical className="mt-0.5 size-5 shrink-0 text-accent" />
                  <div>
                    <span className="font-medium">You are practising.</span> Pretend accounts act like real ones: posts
                    go out, numbers come in, and some posts fail. None of that leaves this app.
                    {live.length ? (
                      <>
                        {" "}
                        <span className="font-medium">
                          {live.map((p) => p.label).join(", ")}{" "}
                          {live.length === 1 ? "is a real account" : "are real accounts"}:
                        </span>{" "}
                        what you say yes to there really goes out.
                      </>
                    ) : null}
                  </div>
                </div>
              ) : null}
              {connected.length ? (
                <section>
                  <h2 className="mb-3 text-[15px] font-semibold">Connected</h2>
                  <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
                    {connected.map((p) => (
                      <PlatformCard
                        key={p.key}
                        bid={bid}
                        p={p}
                        practice={data!.practice_mode}
                        onToken={() => setToken(p)}
                      />
                    ))}
                  </div>
                </section>
              ) : null}
              <section>
                <h2 className="mb-3 text-[15px] font-semibold">
                  {connected.length ? "Add more" : "Connect your first channel"}
                </h2>
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
                  {others.map((p) => (
                    <PlatformCard
                      key={p.key}
                      bid={bid}
                      p={p}
                      practice={data!.practice_mode}
                      onToken={() => setToken(p)}
                    />
                  ))}
                </div>
              </section>
            </div>
          )}
        </TabsContent>
        <TabsContent value="queue">
          <Queue bid={bid} />
        </TabsContent>
      </Tabs>
      <TokenDialog bid={bid} platform={token} onClose={() => setToken(null)} />
    </div>
  );
}
