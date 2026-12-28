/** Decision cards: the single place a founder says yes, no, or "yes, with this change". */
import { Link } from "@tanstack/react-router";
import {
  AlertTriangle,
  AppWindow,
  Banknote,
  Check,
  ChevronRight,
  Clock,
  Compass,
  type LucideIcon,
  Mail,
  Megaphone,
  MousePointerClick,
  Package,
  RotateCcw,
  Scale,
  ShieldCheck,
  Users,
  X,
} from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import {
  aiLabelText,
  Badge,
  Button,
  Field,
  Input,
  LevelBadge,
  PlatformMark,
  platformLabel,
  StatusBadge,
  Textarea,
} from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDateTime, formatMoney, sentence, timeAgo } from "@/lib/format";
import { bpath, useAction, useApi, useSees } from "@/lib/queries";
import type { Check as CheckT, Decision, PostFile } from "@/lib/types";
import { PostFiles } from "./posts/look";
import { CardPreview } from "./preview";
import { HandedBack, TakeBack, TEAM, ThreeWays, useLooking, useSettled, WithUs } from "./review";

const INVALIDATE = (bid: string) => [
  bpath(bid, "/decisions"),
  bpath(bid, "/cockpit"),
  bpath(bid, "/gtm"),
  bpath(bid, "/notifications"),
];

interface PreviewVariant {
  id: string;
  platform: string;
  format: string;
  text: string;
  title?: string;
  thread?: string[];
  media?: PostFile[];
  spec?: { brand?: CheckT; specs?: CheckT; ai_label?: string };
  ab?: "B";
}

/** Turn a forecast into readable rows: `*_minor` values are money, `currency` is a unit, not a row. */
export function forecastRows(forecast: Record<string, unknown>, fallbackCurrency: string | null): [string, string][] {
  const currency = typeof forecast.currency === "string" ? forecast.currency : (fallbackCurrency ?? "USD");
  return Object.entries(forecast)
    .filter(([k, v]) => k !== "currency" && v != null && typeof v !== "object")
    .map(([k, v]) => {
      if (k.endsWith("_minor") && typeof v === "number")
        return [sentence(k.replace(/_minor$/, "")), formatMoney(v, currency)];
      if (typeof v === "number") return [sentence(k), Number.isInteger(v) ? v.toLocaleString() : v.toFixed(2)];
      // A name from the records ("new_subscribers") reads as words.
      return [sentence(k), /^[a-z]+(_[a-z]+)+$/.test(String(v)) ? sentence(String(v)) : String(v)];
    });
}

export function ChecksList({ checks }: { checks: Record<string, CheckT | string | undefined> | undefined }) {
  if (!checks) return null;
  const rows = Object.entries(checks).filter((e): e is [string, CheckT] => typeof e[1] === "object" && e[1] != null);
  return (
    <ul className="space-y-1.5">
      {rows.map(([key, c]) => {
        const tone = !c.passed || c.severity === "block" ? "critical" : c.severity === "review" ? "warning" : "good";
        return (
          <li key={key} className="flex items-start gap-2 text-[13px]">
            {tone === "good" ? (
              <ShieldCheck className="mt-px size-4 shrink-0 text-success" />
            ) : (
              <AlertTriangle
                className={cn("mt-px size-4 shrink-0", tone === "critical" ? "text-destructive" : "text-warning")}
              />
            )}
            <span>
              <span className="font-medium capitalize">{key}</span>
              <span className="text-muted-foreground">{c.issues.length ? `: ${c.issues.join("; ")}` : ": passed"}</span>
            </span>
          </li>
        );
      })}
    </ul>
  );
}

/** What a card is about, by the part of the business that asks. An area we have no sign for yet gets a plain tick. */
const ABOUT: [RegExp, LucideIcon, string][] = [
  [/^gtm\..*(ad|ads|budget)(_|$)/, MousePointerClick, "bg-tone-orange-bg text-tone-orange-fg"],
  [/^gtm\..*(send|newsletter|reply|message|outreach|pitch|sequence)/, Mail, "bg-tone-violet-bg text-tone-violet-fg"],
  [/^gtm\./, Megaphone, "bg-tone-blue-bg text-tone-blue-fg"],
  [/^finance\./, Banknote, "bg-tone-green-bg text-tone-green-fg"],
  [/^people\./, Users, "bg-tone-orange-bg text-tone-orange-fg"],
  [/^legal\./, Scale, "bg-tone-yellow-bg text-tone-yellow-fg"],
  [/^ops\./, Package, "bg-tone-cyan-bg text-tone-cyan-fg"],
  [/^product\./, AppWindow, "bg-tone-violet-bg text-tone-violet-fg"],
  [/^strategy\./, Compass, "bg-tone-blue-bg text-tone-blue-fg"],
];

/** What a card is about, as a small sign. */
export function DecisionMark({ d }: { d: Decision }) {
  const platforms = [...new Set(((d.preview?.variants as PreviewVariant[] | undefined) ?? []).map((v) => v.platform))];
  const [, Icon, tone] = ABOUT.find(([re]) => re.test(d.action_type)) ?? [null, Check, "bg-muted text-foreground/80"];
  return (
    <span className="relative shrink-0 self-start">
      <span aria-hidden className={cn("flex size-9 items-center justify-center rounded-lg", tone)}>
        <Icon className="size-[18px]" />
      </span>
      {platforms[0] ? (
        <span className="absolute -end-1 -bottom-1 rounded-[7px] bg-card p-px">
          <PlatformMark platform={platforms[0]} size={16} />
        </span>
      ) : null}
    </span>
  );
}

/**
 * One card in a list. Its words open it; what can be done with it stands beside them, one press each: review it, send
 * it to our people, or always send its kind.
 */
export function DecisionRow({
  bid,
  d,
  onOpen,
  open = false,
}: {
  bid: string;
  d: Decision;
  onOpen: () => void;
  open?: boolean;
}) {
  const pending = d.status === "pending";
  const withUs = pending && d.review?.with === "projectx";
  return (
    <div className="@container transition-colors hover:bg-muted/40">
      <div className="flex flex-col px-4 py-3 sm:px-5 @3xl:flex-row @3xl:items-center @3xl:gap-4">
        <button
          type="button"
          onClick={onOpen}
          aria-expanded={open}
          className="group flex w-full min-w-0 items-center gap-3.5 rounded-lg text-start focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring @3xl:flex-1"
        >
          <DecisionMark d={d} />
          <span className="min-w-0 flex-1">
            <span className="line-clamp-2 text-sm leading-snug font-medium @xl:line-clamp-1">{d.title}</span>
            <span className="block truncate text-[13px] text-muted-foreground">
              {withUs
                ? d.review?.in_hand
                  ? `${d.review.person ?? "One of our people"} is on it now`
                  : `Waiting for one of our people${d.review?.since ? `, sent ${timeAgo(d.review.since)}` : ""}`
                : pending && d.review?.when_paid
                  ? `Goes to the ${TEAM} when your plan's new checks come, or once there is money in your balance`
                  : (d.why_now ?? d.summary)}
            </span>
          </span>
          {d.review?.with === "you" && d.review.handed_back ? <Badge tone="warning">Back with you</Badge> : null}
          {d.review?.answered_by_us ? (
            <Badge className="max-sm:hidden">By {d.review.person ?? `the ${TEAM}`}</Badge>
          ) : null}
          {d.cost_minor ? (
            <span className="text-sm font-medium tabular">{formatMoney(d.cost_minor, d.currency ?? "USD")}</span>
          ) : null}
          {pending ? null : <StatusBadge status={d.status} />}
          <span className="hidden text-end text-[13px] whitespace-nowrap text-muted-foreground @md:block">
            {timeAgo(d.created_at)}
          </span>
          <ChevronRight
            aria-hidden
            className={cn(
              "size-4 shrink-0 text-muted-foreground transition-transform rtl:rotate-180",
              open ? "rotate-90 rtl:rotate-90" : "group-hover:translate-x-0.5",
            )}
          />
        </button>
        {/* An open card has them at its foot, beside the yes. */}
        {!pending || open ? null : withUs ? (
          <div className="mt-2 ps-[50px] empty:hidden @3xl:mt-0 @3xl:ps-0">
            <TakeBack bid={bid} d={d} />
          </div>
        ) : (
          <div className="mt-2.5 @md:ps-[50px] @3xl:mt-0 @3xl:w-[392px] @3xl:shrink-0 @3xl:ps-0 @3xl:text-end">
            <ThreeWays bid={bid} d={d} onReview={onOpen} />
          </div>
        )}
      </div>
    </div>
  );
}

/** What a card says, word for word, with the words in boxes to change. Clients and our people read the same one. */
export type CardFacts = Pick<
  Decision,
  | "summary"
  | "preview"
  | "payload"
  | "currency"
  | "why_now"
  | "cost_minor"
  | "if_no"
  | "undo"
  | "expires_at"
  | "forecast"
  | "asks"
> & { reasons?: Decision["reasons"] | null };

export function CardBody({
  d,
  editable,
  edits,
  setEdits,
  reply,
  setReply,
  answers = {},
  setAnswers,
  post = null,
  forUs = false,
}: {
  d: CardFacts;
  editable: boolean;
  edits: Record<string, string>;
  setEdits: (e: Record<string, string>) => void;
  reply: string | null;
  setReply: (r: string) => void;
  answers?: Record<string, string>;
  setAnswers?: (a: Record<string, string>) => void;
  post?: ReactNode;
  /** One of our people reads it, for a client. */
  forUs?: boolean;
}) {
  const variants = (d.preview?.variants as PreviewVariant[] | undefined) ?? [];
  const incoming = d.preview?.incoming as string | undefined;
  // Someone changed the words when they said yes: what went out is theirs, not the draft.
  const Title = forUs ? "h3" : "h2"; // on the desk the card sits under its own heading
  const said = (d.payload.edits ?? {}) as Record<string, { text?: string } | undefined>;
  return (
    <>
      {d.summary ? <p className="text-sm leading-relaxed whitespace-pre-line text-foreground/80">{d.summary}</p> : null}
      <CardPreview preview={d.preview} payload={d.payload} currency={d.currency} replyShown={!!incoming} />
      <dl className="grid grid-cols-1 gap-3 rounded-xl bg-muted p-4 text-[13px] empty:hidden sm:grid-cols-2">
        {d.why_now ? (
          <div>
            <dt className="text-muted-foreground">Why now</dt>
            <dd className="mt-0.5 font-medium">{d.why_now}</dd>
          </div>
        ) : null}
        {d.cost_minor != null ? (
          <div>
            <dt className="text-muted-foreground">Cost</dt>
            <dd className="mt-0.5 font-medium tabular">{formatMoney(d.cost_minor, d.currency ?? "USD")}</dd>
          </div>
        ) : null}
        {d.if_no ? (
          <div>
            <dt className="text-muted-foreground">If you say no</dt>
            <dd className="mt-0.5">{d.if_no}</dd>
          </div>
        ) : null}
        {d.undo ? (
          <div>
            <dt className="text-muted-foreground">Undo</dt>
            <dd className="mt-0.5">{d.undo}</dd>
          </div>
        ) : null}
        {d.expires_at ? (
          <div>
            <dt className="text-muted-foreground">Expires</dt>
            <dd className="mt-0.5 flex items-center gap-1">
              <Clock className="size-3.5" />
              {formatDateTime(d.expires_at)}
            </dd>
          </div>
        ) : null}
        {d.forecast
          ? forecastRows(d.forecast, d.currency).map(([label, value]) => (
              <div key={label}>
                <dt className="text-muted-foreground">{label}</dt>
                <dd className="mt-0.5 font-medium tabular">{value}</dd>
              </div>
            ))
          : null}
      </dl>
      {d.reasons?.length ? (
        <div>
          <Title className="mb-2 text-[13px] font-semibold">
            {forUs ? "Why a person looks at it" : "Why this needs you"}
          </Title>
          <ul className="space-y-1 text-[13px] text-foreground/80">
            {d.reasons.map((r) => (
              <li key={r.code}>· {r.message}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {editable && d.asks?.length ? (
        <div className="grid gap-3 sm:grid-cols-2">
          {d.asks.map((a) => (
            <Field key={a.key} label={a.label} hint="If you have it">
              {(id) => (
                <Input
                  id={id}
                  type={a.kind}
                  min={a.kind === "number" ? 0 : undefined}
                  value={answers[a.key] ?? ""}
                  onChange={(e) => setAnswers?.({ ...answers, [a.key]: e.target.value })}
                />
              )}
            </Field>
          ))}
        </div>
      ) : null}

      {incoming ? (
        <div className="space-y-3">
          <div className="rounded-xl rounded-tl-[4px] bg-muted px-4 py-3 text-sm">{incoming}</div>
          <div>
            <label htmlFor="reply" className="mb-1.5 block text-[13px] font-medium text-foreground/80">
              {forUs ? "The reply" : "Your reply"}
            </label>
            <Textarea
              id="reply"
              rows={4}
              disabled={!editable}
              value={reply ?? String(d.payload.text ?? "")}
              onChange={(e) => setReply(e.target.value)}
            />
          </div>
        </div>
      ) : null}

      {variants.length ? (
        <div className="space-y-4">
          <ChecksList checks={(d.preview?.checks as Record<string, CheckT>) ?? undefined} />
          {post}
          {variants.map((v) => (
            <div key={v.id} className="overflow-hidden rounded-2xl ring-1 ring-border">
              <div className="flex items-center gap-2 px-4 py-2.5 hairline-b">
                <PlatformMark platform={v.platform} />
                <span className="text-[13px] font-medium">{platformLabel(v.platform)}</span>
                {v.ab ? <Badge tone="accent">Version B · posts 2 days later</Badge> : null}
                <span className="text-xs text-muted-foreground">{sentence(v.format)}</span>
                {aiLabelText(v.spec?.ai_label) ? (
                  <Badge className="ml-auto">{aiLabelText(v.spec?.ai_label)}</Badge>
                ) : null}
              </div>
              <Textarea
                aria-label={`${v.platform} text`}
                rows={6}
                disabled={!editable}
                className="field-sizing-content max-h-[480px] min-h-32 rounded-none border-0 focus:shadow-[inset_0_0_0_0_transparent]"
                value={edits[v.id] ?? said[v.id]?.text ?? v.text}
                onChange={(e) => setEdits({ ...edits, [v.id]: e.target.value })}
              />
              {v.thread?.length ? (
                <ol className="space-y-2 px-4 pb-3 text-sm">
                  {v.thread.map((part, i) => (
                    // biome-ignore lint/suspicious/noArrayIndexKey: the parts of a thread only have their place
                    <li key={i} dir="auto" className="rounded-xl bg-muted px-3 py-2 break-words">
                      <span className="block text-xs text-muted-foreground">
                        Then, post {i + 2} of {(v.thread?.length ?? 0) + 1}
                      </span>
                      <span className="whitespace-pre-wrap">{part}</span>
                    </li>
                  ))}
                </ol>
              ) : null}
              {v.media?.length ? (
                <div className="px-4 pb-4">
                  <PostFiles media={v.media} rounded />
                </div>
              ) : null}
              {v.spec?.specs?.issues.length ? (
                <div className="px-4 pb-3">
                  <ChecksList checks={{ specs: v.spec.specs }} />
                </div>
              ) : null}
            </div>
          ))}
        </div>
      ) : null}
    </>
  );
}

/** The full decision, shown in place under its row: details, edits, and the buttons. No drawer. */
export function DecisionPanel({ bid, id, onClose }: { bid: string; id: string; onClose: () => void }) {
  const { data: d } = useApi<Decision>(bpath(bid, `/decisions/${id}`));
  const { data: reasons } = useApi<{ code: string; label: string }[]>(bpath(bid, "/decisions/reasons"));
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [reply, setReply] = useState<string | null>(null);
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState("");
  const [answers, setAnswers] = useState<Record<string, string>>({});
  // biome-ignore lint/correctness/useExhaustiveDependencies: deliberately resets local state when the selection changes
  useEffect(() => {
    setEdits({});
    setReply(null);
    setRejecting(false);
    setNote("");
    setAnswers({});
  }, [id]);

  const approve = useAction(
    (option?: string) => {
      const patch: Record<string, unknown> = {};
      if (Object.keys(edits).length)
        patch.edits = Object.fromEntries(Object.entries(edits).map(([k, text]) => [k, { text }]));
      if (reply != null) patch.text = reply;
      return api.post(bpath(bid, `/decisions/${id}/approve`), {
        payload_patch: Object.keys(patch).length ? patch : null,
        option: option ?? null,
        note: note || null,
        result: Object.keys(answers).length ? answers : null,
      });
    },
    {
      invalidate: INVALIDATE(bid),
      success: d?.kind === "manual_task" ? "Marked done" : "Approved",
      onSuccess: onClose,
    },
  );
  const reject = useAction(
    (code: string) => api.post(bpath(bid, `/decisions/${id}/reject`), { reason_code: code, note: note || null }),
    {
      invalidate: INVALIDATE(bid),
      success: "Declined. We'll learn from it.",
      onSuccess: onClose,
    },
  );
  const undo = useAction(() => api.post(bpath(bid, `/decisions/${id}/undo`), {}), {
    invalidate: INVALIDATE(bid),
    success: "Undone",
  });

  const pending = d?.status === "pending";
  const withUs = pending && d?.review?.with === "projectx";
  // Someone who may only look sees whose answer it needs, not buttons the server would refuse.
  const looking = useLooking(bid);
  const whole = useSees(bid);
  const settled = useSettled();

  const footer: ReactNode = withUs ? null : d && pending && looking ? (
    <p className="me-auto text-sm text-muted-foreground">
      This waits for a yes from someone who can make changes here.
    </p>
  ) : d && pending ? (
    rejecting ? (
      <div className="w-full space-y-3">
        <Textarea
          rows={2}
          placeholder="Optional note: what should change next time?"
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
        <div className="flex flex-wrap gap-2">
          {reasons?.map((r) => (
            <Button
              key={r.code}
              size="sm"
              onClick={() => reject.mutate(r.code)}
              loading={reject.isPending && reject.variables === r.code}
            >
              {r.label}
            </Button>
          ))}
          <Button size="sm" variant="ghost" onClick={() => setRejecting(false)}>
            Cancel
          </Button>
        </div>
      </div>
    ) : d.kind === "choice" && d.options ? (
      d.options.map((o) => (
        <Button
          key={o.key}
          variant="secondary"
          onClick={() => approve.mutate(o.key)}
          loading={approve.isPending && approve.variables === o.key}
        >
          {o.label}
        </Button>
      ))
    ) : (
      <>
        <Button variant="ghost" icon={<X className="size-4" />} onClick={() => setRejecting(true)}>
          {d.kind === "manual_task" ? "Skip" : "Decline"}
        </Button>
        <Button
          variant="primary"
          icon={<Check className="size-4" />}
          onClick={() => settled() && approve.mutate(undefined)}
          loading={approve.isPending}
        >
          {d.kind === "manual_task"
            ? "Mark done"
            : Object.keys(edits).length || reply != null
              ? "Approve with edits"
              : d.kind === "promotion"
                ? "Promote"
                : (d.yes ?? "Approve")}
        </Button>
      </>
    )
  ) : d?.can_undo && !looking ? (
    <Button icon={<RotateCcw className="size-4" />} onClick={() => undo.mutate()} loading={undo.isPending}>
      Undo
    </Button>
  ) : null;

  return (
    <div className="bg-muted/40 px-5 pt-1 pb-5">
      {!d ? null : (
        <div className="space-y-6 pt-4">
          <WithUs bid={bid} d={d} />
          <HandedBack d={d} />
          <div className="flex flex-wrap items-center gap-2 text-[13px] text-muted-foreground">
            <LevelBadge level={d.level} label={d.level_label} />
            <span>{sentence(d.action_type.split(".").pop() ?? "")}</span>
            {whole && pending && !looking && !withUs ? (
              <Link
                to={`/b/${bid}/experts` as never}
                search={{ tab: "ask", decision: d.id } as never}
                className="ms-auto text-foreground/80 hover:text-link"
              >
                Ask an expert first
              </Link>
            ) : null}
          </div>
          <CardBody
            d={d}
            editable={pending && !looking && !withUs}
            edits={edits}
            setEdits={setEdits}
            reply={reply}
            setReply={setReply}
            answers={answers}
            setAnswers={setAnswers}
            post={
              d.subject_type === "content" && d.subject_id ? (
                <Link
                  to={`/b/${bid}/content` as never}
                  search={{ item: d.subject_id } as never}
                  className="inline-block text-[13px] font-medium text-link hover:underline"
                >
                  Open the post: see how it looks, change its time
                </Link>
              ) : null
            }
          />

          {!pending ? (
            <div className="rounded-xl bg-muted p-4 text-[13px]">
              <div className="font-medium capitalize">
                {d.status.replace(/_/g, " ")}
                {d.decided_at ? ` · ${formatDateTime(d.decided_at)}` : ""}
              </div>
              {d.review?.answered_by_us ? (
                <div className="text-muted-foreground">
                  Reviewed for you by {d.review.person ? `${d.review.person} from the ${TEAM}` : `the ${TEAM}`}
                  {d.edited ? ", who changed it first" : ""}
                </div>
              ) : null}
              {d.reason_code ? <div className="text-muted-foreground">Reason: {sentence(d.reason_code)}</div> : null}
              {d.note ? <div className="text-muted-foreground">Note: {d.note}</div> : null}
              {d.result && Object.keys(d.result).length ? (
                <details className="mt-2">
                  <summary className="cursor-pointer text-muted-foreground">What the system noted</summary>
                  <pre className="mt-1 overflow-x-auto font-mono text-xs text-muted-foreground">
                    {JSON.stringify(d.result, null, 2)}
                  </pre>
                </details>
              ) : null}
            </div>
          ) : null}
        </div>
      )}
      {/* In sight however long the card is: the yes, the no, and the two ways to hand it over. */}
      {footer ? (
        <div className="sticky bottom-[calc(56px+env(safe-area-inset-bottom))] z-10 -mx-5 mt-6 -mb-5 flex flex-wrap items-center justify-end gap-x-3 gap-y-2.5 bg-card/95 px-5 py-3 shadow-[inset_0_1px_0_0_var(--border)] backdrop-blur lg:bottom-0">
          {d && pending && !looking && !rejecting ? (
            <ThreeWays bid={bid} d={d} onSent={onClose} className="w-auto flex-1 basis-72" />
          ) : null}
          <div className={cn("flex flex-wrap items-center justify-end gap-2", rejecting && "w-full")}>{footer}</div>
        </div>
      ) : null}
    </div>
  );
}

/** A list of decisions where a row opens in place. One open at a time; answering closes it. */
export function DecisionList({
  bid,
  items,
  openId,
  onToggle,
}: {
  bid: string;
  items: Decision[];
  openId: string | null;
  onToggle: (id: string | null) => void;
}) {
  // A link (from a notification, say) can open a card far down the list: bring it into sight. A click never moves it.
  const opened = useRef<HTMLDivElement>(null);
  // biome-ignore lint/correctness/useExhaustiveDependencies: only when another card is opened
  useEffect(() => {
    const top = opened.current?.getBoundingClientRect().top;
    if (top !== undefined && (top < 0 || top > window.innerHeight - 160))
      opened.current?.scrollIntoView?.({ block: "start" });
  }, [openId]);
  return (
    <div className="divide-y divide-border">
      {items.map((d) => {
        const open = openId === d.id;
        return (
          <div key={d.id} ref={open ? opened : undefined} className="relative scroll-mt-20">
            <DecisionRow bid={bid} d={d} open={open} onOpen={() => onToggle(open ? null : d.id)} />
            {open ? <DecisionPanel bid={bid} id={d.id} onClose={() => onToggle(null)} /> : null}
          </div>
        );
      })}
    </div>
  );
}
