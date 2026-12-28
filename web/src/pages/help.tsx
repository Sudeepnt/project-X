/** People who help: what needs a person, who it goes to, and what that costs. */
import { Link, useNavigate, useParams } from "@tanstack/react-router";
import { Eye, Hand, HeartHandshake } from "lucide-react";
import { type FormEvent, useState } from "react";
import { asBefore, type Press, Price, SendAll, SendWays, TEAM } from "@/components/review";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Field,
  Input,
  PageHeader,
  Segmented,
  Select,
  Sheet,
  Textarea,
} from "@/components/ui";
import { areaPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { type Included, newOnesOn } from "@/lib/checks";
import { formatDateTime, formatMoney, formatNumber, sentence, timeAgo } from "@/lib/format";
import { bpath, useAction, useApi, useBid, useMe } from "@/lib/queries";
import { KIND } from "@/village/kinds";
import { Line } from "@/village/panel";
import { LoadError, Loading } from "./system";

interface Item {
  id: string;
  kind: string;
  title: string;
  details: string;
  pack: string | null;
  decision_id: string | null;
  handler: "founder" | "team" | "projectx";
  /** What "always" on this one would stand for. Nothing when it is of no kind. */
  always: string | null;
  assignee_id: string | null;
  status: "open" | "claimed" | "done" | "cancelled";
  returned_reason: string | null;
  finished_at: string | null;
  finished_as: string | null;
  note: string | null;
  charge_minor: number;
  currency: string | null;
  /** Paid by a check the plan includes. */
  included: boolean;
  created_at: string;
}
interface Wallet {
  currency: string;
  balance_minor: number;
  held_minor: number;
  available_minor: number;
  touch_price_minor: number;
  included: Included;
  touches_left: number | null;
  topup_options_minor: number[];
  can_top_up: boolean;
  low: boolean;
}
interface Minutes {
  human_minutes: number;
  founder_and_team_minutes_in_product: number;
  projectx_minutes: number;
  previous_months: { month: string; human_minutes: number }[];
}
interface Rule {
  scope: string;
  title: string;
  to: string;
  assignee_id: string | null;
}
interface Person {
  user_id: string;
  name: string;
  role: string;
}

const where = (i: Item, people: Person[]) =>
  i.handler === "projectx"
    ? i.status === "claimed"
      ? "A Project X person is on it"
      : "Waiting for a Project X person"
    : i.handler === "team"
      ? `With ${people.find((p) => p.user_id === i.assignee_id)?.name ?? "your team"}`
      : "With you";

function Ask({ bid, open, onClose }: { bid: string; open: boolean; onClose: () => void }) {
  const [title, setTitle] = useState("");
  const [details, setDetails] = useState("");
  const send = useAction(() => api.post<Item>(bpath(bid, "/help"), { title, details, to: "projectx" }), {
    invalidate: [bpath(bid, "/help"), bpath(bid, "/wallet")],
    success: (r) =>
      r.handler === "projectx"
        ? "Sent. You'll hear when it's done."
        : "Written down. It goes to them by itself once you add to your help balance.",
    onSuccess: () => {
      setTitle("");
      setDetails("");
      onClose();
    },
  });
  return (
    <Sheet
      open={open}
      onOpenChange={(o) => !o && onClose()}
      title="Ask a person"
      subtitle="Someone at Project X does it, and you only pay when it's finished."
    >
      <form
        className="space-y-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          send.mutate();
        }}
      >
        <Field label="What do you need?">
          {(id) => (
            <Input
              id={id}
              required
              minLength={3}
              maxLength={200}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          )}
        </Field>
        <Field label="Anything they should know">
          {(id) => <Textarea id={id} value={details} onChange={(e) => setDetails(e.target.value)} />}
        </Field>
        <Button type="submit" variant="primary" loading={send.isPending}>
          Send it
        </Button>
      </form>
    </Sheet>
  );
}

/** Hand a piece of work to our people from where it stands: this one, or every one like it from now on. */
function SendWork({
  bid,
  i,
  onOpen,
  onSent,
}: {
  bid: string;
  i: Item;
  /** Opens it to be done, where it isn't open yet. */
  onOpen?: () => void;
  onSent?: () => void;
}) {
  const press = (always: boolean): Press => ({
    path: `/help/${i.id}/send`,
    always,
    body: { to: "projectx", always },
    said: () =>
      always ? `“${i.always}” always goes to the ${TEAM} now.` : `Sent to the ${TEAM}. You'll hear when it's done.`,
    back: async (r) => {
      await asBefore(bid, r);
      await api.post(bpath(bid, `/help/${i.id}/send`), { to: "me" });
    },
  });
  return (
    <SendWays
      bid={bid}
      name={i.title}
      first={
        onOpen
          ? i.decision_id
            ? { word: "Review", icon: <Eye />, press: onOpen }
            : { word: "Do it myself", icon: <Hand />, press: onOpen }
          : undefined
      }
      once={press(false)}
      always={i.always ? { ...press(true), kind: i.always } : null}
      hint="One of our people does it for you."
      onSent={onSent}
    />
  );
}

function ItemSheet({
  bid,
  id,
  people,
  onClose,
}: {
  bid: string;
  id: string | null;
  people: Person[];
  onClose: () => void;
}) {
  const { data: item } = useApi<Item>(id ? bpath(bid, `/help/${id}`) : null);
  const navigate = useNavigate();
  const [note, setNote] = useState("");
  const again = {
    invalidate: [bpath(bid, "/help"), bpath(bid, "/wallet"), bpath(bid, "/decisions")],
    onSuccess: onClose,
  };
  const give = useAction(
    (to: string) =>
      api.post<Item>(bpath(bid, `/help/${id}/send`), to === "me" ? { to } : { to: "team", assignee_id: to }),
    { ...again, success: (r) => (r.handler === "team" ? "Given to them" : "It's back with you") },
  );
  const done = useAction(() => api.post(bpath(bid, `/help/${id}/done`), { note }), {
    ...again,
    success: "Marked as done",
  });
  const cancel = useAction(() => api.post(bpath(bid, `/help/${id}/cancel`)), { ...again, success: "Dropped" });
  const open = item?.status === "open";
  return (
    <Sheet
      open={!!id}
      onOpenChange={(o) => !o && onClose()}
      title={item?.title ?? "Loading"}
      subtitle={item ? `${KIND[item.kind] ?? sentence(item.kind)}, ${timeAgo(item.created_at)}` : undefined}
      footer={
        item && open && item.handler !== "projectx" ? (
          <>
            <Button variant="ghost" loading={cancel.isPending} onClick={() => cancel.mutate()}>
              No longer needed
            </Button>
            {item.decision_id ? (
              <Button
                variant="primary"
                onClick={() => navigate({ to: `/b/${bid}/decisions/${item.decision_id}` as string })}
              >
                Open the decision
              </Button>
            ) : (
              <Button variant="primary" loading={done.isPending} onClick={() => done.mutate()}>
                I've done it
              </Button>
            )}
          </>
        ) : null
      }
    >
      {item ? (
        <div className="space-y-5">
          <Badge tone={item.status === "done" ? "good" : item.handler === "projectx" ? "accent" : "warning"}>
            {item.status === "done" ? "Done" : item.status === "cancelled" ? "Dropped" : where(item, people)}
          </Badge>
          {item.returned_reason ? (
            <div className="rounded-xl bg-warning/12 p-3.5 text-sm">
              <p className="font-medium">Handed back to you</p>
              <p className="mt-0.5">{item.returned_reason}</p>
            </div>
          ) : null}
          {item.details ? <p className="text-sm whitespace-pre-wrap">{item.details}</p> : null}
          {item.note ? (
            <div>
              <p className="text-[13px] font-medium text-foreground/80">What was done</p>
              <p className="mt-1 text-sm whitespace-pre-wrap">{item.note}</p>
            </div>
          ) : null}
          {open ? (
            <div className="space-y-3 rounded-xl bg-muted p-4">
              {item.handler === "projectx" ? (
                <Button size="sm" loading={give.isPending} onClick={() => give.mutate("me")}>
                  Take it back
                </Button>
              ) : (
                <div>
                  <SendWork bid={bid} i={item} onSent={onClose} />
                  <Price bid={bid} each={false} className="mt-1.5 block text-[13px] text-muted-foreground" />
                </div>
              )}
              {people.length && item.handler !== "projectx" ? (
                <Field label="Or give it to someone in your business">
                  {(fid) => (
                    <Select
                      id={fid}
                      value={item.handler === "team" ? (item.assignee_id ?? "") : ""}
                      disabled={give.isPending}
                      onChange={(e) => e.target.value && give.mutate(e.target.value)}
                    >
                      <option value="">Choose a person</option>
                      {people.map((p) => (
                        <option key={p.user_id} value={p.user_id}>
                          {p.name}
                        </option>
                      ))}
                      {item.handler === "team" ? <option value="me">Me</option> : null}
                    </Select>
                  )}
                </Field>
              ) : null}
            </div>
          ) : null}
          {open && item.handler !== "projectx" && !item.decision_id ? (
            <Field label="A note, if you've done it yourself">
              {(fid) => <Textarea id={fid} value={note} onChange={(e) => setNote(e.target.value)} />}
            </Field>
          ) : null}
        </div>
      ) : null}
    </Sheet>
  );
}

export function Help() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  const navigate = useNavigate();
  const { data: me } = useMe();
  const [show, setShow] = useState<"open" | "done">("open");
  const [asking, setAsking] = useState(false);
  const { data, error, refetch } = useApi<{ items: Item[]; wallet: Wallet }>(bpath(bid, `/help?status=${show}`), {
    refetchInterval: 20_000,
  });
  const { data: minutes } = useApi<Minutes>(bpath(bid, "/help/minutes"));
  const { data: rules } = useApi<{ rules: Rule[] }>(bpath(bid, "/help/rules"));
  const { data: members } = useApi<Person[]>(bpath(bid, "/members"));
  const away = (rules?.rules ?? []).filter((r) => r.to !== "founder" && r.to !== "me"); // what they keep isn't sent on
  const people = (members ?? []).filter((p) => p.user_id !== me?.user?.id && p.role !== "viewer");
  const stop = useAction((scope: string) => api.delete(bpath(bid, `/help/rules/${encodeURIComponent(scope)}`)), {
    invalidate: [bpath(bid, "/help/rules")],
    success: "It will come to you again",
  });
  const topUp = useAction(
    (amount: number) => api.post<{ url: string }>(bpath(bid, "/wallet/topup"), { amount_minor: amount }),
    {
      onSuccess: (r) => {
        const { url } = r;
        if (url) window.location.assign(url);
      },
    },
  );
  const open = (item: string | null) => navigate({ to: `/b/${bid}/help${item ? `/${item}` : ""}` as string });
  const w = data?.wallet;
  return (
    <div>
      <PageHeader
        title="People who help"
        subtitle="Some work needs a person. Do it yourself, give it to your team, or send it to someone at Project X."
        actions={
          <Button variant="primary" onClick={() => setAsking(true)}>
            Ask a person
          </Button>
        }
      />
      <p className="mb-5 text-sm text-foreground/80">
        Need an accountant, a lawyer or another licensed expert?{" "}
        <Link to={areaPath(bid, "experts") as string} className="font-medium text-link hover:underline">
          Ask an expert
        </Link>
      </p>
      {error ? (
        <LoadError error={error} retry={refetch} />
      ) : !data || !w ? (
        <Loading />
      ) : (
        <div className="grid items-start gap-5 lg:grid-cols-[1fr_300px]">
          <Card className="overflow-hidden">
            <CardHeader
              title={show === "open" ? "Needs a person" : "Finished"}
              action={
                <Segmented
                  size="sm"
                  value={show}
                  onChange={setShow}
                  options={[
                    { value: "open", label: "Open" },
                    { value: "done", label: "Finished" },
                  ]}
                />
              }
            />
            {show === "open" ? <SendAll bid={bid} className="mb-2" /> : null}
            {data.items.length ? (
              <ul className="px-2 pb-2">
                {data.items.map((i) => (
                  <li key={i.id}>
                    <button
                      type="button"
                      onClick={() => open(i.id)}
                      className="flex w-full items-center gap-4 rounded-xl px-3 py-3 text-left hover:bg-muted"
                    >
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium">{i.title}</span>
                        <span className="block truncate text-[13px] text-muted-foreground">
                          {show === "done"
                            ? formatDateTime(i.finished_at)
                            : `${where(i, people)}, ${timeAgo(i.created_at)}`}
                        </span>
                      </span>
                      {i.returned_reason && i.status === "open" ? <Badge tone="warning">Back with you</Badge> : null}
                      {i.charge_minor ? (
                        <span className="tabular text-[13px] text-muted-foreground">
                          {formatMoney(i.charge_minor, i.currency ?? "USD")}
                        </span>
                      ) : i.included && i.finished_as === "projectx" ? (
                        <span className="text-[13px] text-muted-foreground">In your plan</span>
                      ) : null}
                    </button>
                    {i.status === "open" && i.handler === "founder" ? (
                      <div className="px-3 pb-3">
                        <SendWork
                          bid={bid}
                          i={i}
                          onOpen={() =>
                            i.decision_id
                              ? navigate({ to: `/b/${bid}/decisions/${i.decision_id}` as string })
                              : open(i.id)
                          }
                        />
                      </div>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState
                icon={<HeartHandshake className="size-6" />}
                title={show === "open" ? "Nothing needs a person" : "Nothing finished yet"}
                body={show === "open" ? "When an agent gets stuck, or you ask for help, it shows up here." : undefined}
              />
            )}
          </Card>
          <div className="space-y-5">
            <Card className="p-5">
              {w.included.a_month === 0 ? null : (
                <div className="mb-4 border-b border-border pb-4">
                  <p className="text-[13px] font-medium text-foreground/80">Checks by our people in your plan</p>
                  <p className="tabular mt-1 text-[28px] font-semibold tracking-[-0.03em]">
                    {w.included.left === null ? "No limit" : formatNumber(w.included.left)}
                    {w.included.left === null ? null : (
                      <span className="text-[15px] font-normal tracking-normal text-muted-foreground">
                        {" "}
                        of {formatNumber(w.included.a_month)} left this month
                      </span>
                    )}
                  </p>
                  <p className="mt-0.5 text-[13px] text-muted-foreground">
                    Each thing they finish for you counts as one.
                    {w.included.left === null ? "" : ` New ones come on ${newOnesOn(w.included)}.`}
                  </p>
                </div>
              )}
              <p className="text-[13px] font-medium text-foreground/80">Your balance for help</p>
              <p className="tabular mt-1 text-[28px] font-semibold tracking-[-0.03em]">
                {formatMoney(w.available_minor, w.currency)}
              </p>
              <p className="mt-0.5 text-[13px] text-muted-foreground">
                {w.included.a_month === 0 ? "" : "Used only after the checks in your plan. "}
                {formatMoney(w.touch_price_minor, w.currency)} for each thing they finish
                {w.available_minor >= w.touch_price_minor && w.touch_price_minor > 0
                  ? `, so enough for ${formatNumber(Math.floor(w.available_minor / w.touch_price_minor))}.`
                  : "."}
              </p>
              {w.held_minor ? (
                <Line label="Set aside for open work">{formatMoney(w.held_minor, w.currency)}</Line>
              ) : null}
              {w.can_top_up ? (
                <div className="mt-3 flex flex-wrap gap-2">
                  {w.topup_options_minor.map((a) => (
                    <Button key={a} size="sm" loading={topUp.isPending} onClick={() => topUp.mutate(a)}>
                      Add {formatMoney(a, w.currency)}
                    </Button>
                  ))}
                </div>
              ) : (
                <p className="mt-3 text-[13px] text-muted-foreground">Adding money isn't switched on yet.</p>
              )}
            </Card>
            {minutes ? (
              <Card className="p-5">
                <p className="text-[13px] font-medium text-foreground/80">People's time on your business this month</p>
                <p className="tabular mt-1 text-[28px] font-semibold tracking-[-0.03em]">
                  {Math.round(minutes.human_minutes)} min
                </p>
                <div className="mt-1">
                  <Line label="You and your team">{Math.round(minutes.founder_and_team_minutes_in_product)} min</Line>
                  <Line label="Project X people">{Math.round(minutes.projectx_minutes)} min</Line>
                </div>
              </Card>
            ) : null}
            {away.length ? (
              <Card className="p-5">
                <p className="mb-1 text-[13px] font-medium text-foreground/80">Sent on without asking you</p>
                {away.map((r) => (
                  <div key={r.scope} className="flex items-center justify-between gap-2 py-1.5 text-sm">
                    <span className="min-w-0">
                      <span className="block truncate">{r.title}</span>
                      <span className="block text-xs text-muted-foreground">
                        to{" "}
                        {r.to === "projectx"
                          ? "Project X"
                          : r.to === "team"
                            ? (people.find((p) => p.user_id === r.assignee_id)?.name ?? "your team")
                            : "you"}
                      </span>
                    </span>
                    <Button size="sm" variant="ghost" disabled={stop.isPending} onClick={() => stop.mutate(r.scope)}>
                      Stop
                    </Button>
                  </div>
                ))}
              </Card>
            ) : null}
          </div>
        </div>
      )}
      <Ask bid={bid} open={asking} onClose={() => setAsking(false)} />
      <ItemSheet key={id} bid={bid} id={id ?? null} people={people} onClose={() => open(null)} />
    </div>
  );
}
