/** Connections: the accounts the business runs on (getting paid, sending email, the AI itself), your own or ours. */
import { useEffect, useRef, useState } from "react";
import { Loaded, Section, useParam } from "@/components/kit";
import { Button, Card, Field, Input, Select, Sheet } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { areaPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { bpath, useAction, useApi } from "@/lib/queries";
import { CopyButton, extrasPaths, GoPath, Notice, OwnerOnly, Pill, Reach, useIsOwner } from "./parts";
import type { Tool, ToolField } from "./types";
import { CATEGORIES, reachOf, toolWord } from "./words";

export function ConnectionsTab({ bid }: { bid: string }) {
  const list = useApi<{ items: Tool[] }>(bpath(bid, "/integrations"));
  const owner = useIsOwner(bid);
  const [open, setOpen] = useParam("tool");
  const [back, setBack] = useParam("stripe");
  const check = useAction(() => api.post<{ status: string }>(bpath(bid, "/integrations/stripe/refresh")), {
    invalidate: extrasPaths(bid, "/integrations"),
    success: (r) => (r.status === "ok" ? "You can take card payments now" : "The sign-up isn't finished yet"),
  });
  // Coming back from the payment company's own sign-up: look once whether it is finished.
  const looked = useRef(false);
  useEffect(() => {
    if (back !== "done" || looked.current) return;
    looked.current = true;
    setBack(null);
    check.mutate();
  }, [back, setBack, check]);
  return (
    <>
      <Section
        title="Accounts this runs on"
        subtitle="Use our account where we have one, or bring your own. Before you connect anything, you see what it may see and do."
      >
        {owner ? null : <OwnerOnly />}
        <Loaded query={list} rows={4}>
          {(d) => {
            const known = CATEGORIES.map(([c]) => c);
            const groups = [
              ...CATEGORIES.map(([c, label]) => ({ label, tools: d.items.filter((t) => t.category === c) })),
              { label: "Other", tools: d.items.filter((t) => !known.includes(t.category)) },
            ].filter((g) => g.tools.length);
            const chosen = d.items.find((t) => t.tool === open);
            return (
              <div className="space-y-6">
                {groups.map((g) => (
                  <div key={g.label}>
                    <h3 className="mb-2 text-sm font-semibold">{g.label}</h3>
                    <div className="grid gap-3 sm:grid-cols-2">
                      {g.tools.map((t) => (
                        <Card key={t.tool} className="flex flex-col gap-2 p-4">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="font-medium">{t.title}</span>
                            <Pill word={toolWord(t)} />
                          </div>
                          <p className="flex-1 text-sm text-foreground/80">{about(t)}</p>
                          {t.last_error ? <p className="text-[13px] text-destructive">{t.last_error}</p> : null}
                          <div>
                            <Button
                              size="sm"
                              onClick={() => setOpen(t.tool)}
                              aria-label={`${t.mode === "off" ? "See and connect" : "Open"}: ${t.title}`}
                            >
                              {t.mode === "off" ? "See and connect" : "Open"}
                            </Button>
                          </div>
                        </Card>
                      ))}
                    </div>
                  </div>
                ))}
                {chosen ? (
                  <ToolSheet key={chosen.tool} bid={bid} t={chosen} owner={owner} onClose={() => setOpen(null)} />
                ) : null}
              </div>
            );
          }}
        </Loaded>
      </Section>
      <Section title="The other apps you use">
        <p className="text-sm text-foreground/80">
          Your calendar, customer list, chat and hundreds of other apps are connected under{" "}
          <GoPath path={areaPath(bid, "tools")}>Tools</GoPath>, where you also say how far the AI may go in each.
        </p>
      </Section>
    </>
  );
}

/** What the server suggests to type is a hint for people only when it isn't a bare value; those go in the box in grey. */
const isExample = (hint: string) => !!hint && !hint.includes(" ");

const LABELS: Record<string, string> = {
  api_key: "Secret key",
  key_id: "Key id",
  client_id: "App name (called “client id”)",
  client_secret: "App secret (called “client secret”)",
  secret_key: "Secret key",
  key_secret: "Key secret",
  webhook_secret: "Signing secret for news about payments",
  webhook_id: "Number of the news address (called “webhook id”)",
  starttls: "Safe connection",
  base_url: "Address of the server",
  small: "Name of the small model",
  mid: "Name of the middle model",
  frontier: "Name of the large model",
};

/** Where the server's own hint speaks to a programmer, this says the same to everyone else. */
const HINTS: Record<string, string> = {
  "razorpay.webhook_secret":
    "The one you chose at Razorpay for news about payments. Without it payments are still found, a few minutes later.",
  "stripe.webhook_secret": "We make one for you when you leave this empty.",
  "paypal.webhook_id": "We make one for you when you leave this empty.",
  "paypal.client_id": "You find it in PayPal's page for developers, under the app you made there.",
};
/** What a connection is for, in everyday words. A tool not named here is described as the server does. */
const ABOUT: Record<string, string> = {
  smtp: "Invoices, replies and reminders leave from your own email address, through Google, Microsoft or any other mail company.",
  openai_compat:
    "For everyday writing and sorting, on a server of your own or one you rent. For people who already have one.",
  anthropic: "Your own account at Claude's maker, for hard jobs such as writing long texts and building pages.",
};
const about = (t: Tool) => ABOUT[t.tool] ?? t.description;

function KeyField({
  tool,
  f,
  known,
  value,
  onChange,
}: {
  tool: string;
  f: ToolField;
  known: Record<string, unknown>;
  value: string;
  onChange: (v: string) => void;
}) {
  const label = LABELS[f.name] ?? f.label;
  const optional = f.required ? "" : "You can leave this empty. ";
  const said = HINTS[`${tool}.${f.name}`] ?? (isExample(f.hint) || f.name === "from_address" ? "" : f.hint);
  const kept = known[`${f.name}_hint`];
  const hint = `${optional}${kept ? `The one in use ends in ${String(kept).replace(/^…/, "")}. ` : ""}${said.charAt(0).toUpperCase()}${said.slice(1)}`;
  if (f.name === "starttls" || f.name === "mode")
    return (
      <Field label={f.name === "mode" ? "Real or trying out" : label}>
        {(id) => (
          <Select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
            {f.name === "mode" ? (
              <>
                <option value="">Real payments</option>
                <option value="sandbox">Only trying out</option>
              </>
            ) : (
              <>
                <option value="">Yes, as most servers want</option>
                <option value="false">No</option>
              </>
            )}
          </Select>
        )}
      </Field>
    );
  return (
    <Field label={label} hint={hint.trim() || undefined}>
      {(id) => (
        <Input
          id={id}
          type={f.secret ? "password" : "text"}
          autoComplete="off"
          spellCheck={false}
          placeholder={
            (isExample(f.hint) && !HINTS[`${tool}.${f.name}`]) || f.name === "from_address" ? f.hint : undefined
          }
          value={value}
          onChange={(e) => onChange(e.target.value)}
        />
      )}
    </Field>
  );
}

function ToolSheet({ bid, t, owner, onClose }: { bid: string; t: Tool; owner: boolean; onClose: () => void }) {
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      t.fields.map((f) => {
        const now = f.secret ? undefined : t.settings[f.name];
        if (f.name === "starttls") return [f.name, now === false || now === "false" ? "false" : ""];
        if (f.name === "mode") return [f.name, now === "sandbox" ? "sandbox" : ""];
        return [f.name, now == null ? "" : String(now)];
      }),
    ),
  );
  const again = { invalidate: extrasPaths(bid, "/integrations") };
  const path = bpath(bid, `/integrations/${t.tool}`);
  const save = useAction(
    () =>
      api.put(path, {
        values: Object.fromEntries(
          Object.entries(values)
            .map(([k, v]) => [k, v.trim()])
            .filter(([, v]) => v),
        ),
      }),
    { ...again, success: `${t.title}: tested and connected`, onSuccess: onClose },
  );
  const ours = useAction(() => api.post<{ onboarding_url?: string }>(`${path}/platform`), {
    ...again,
    success: (r) => (r.onboarding_url ? "Finish the sign-up on the next page" : "Now using ours"),
    onSuccess: (r) => {
      if (r.onboarding_url) window.location.assign(r.onboarding_url);
      else onClose();
    },
  });
  const off = useAction(() => api.delete(path), { ...again, success: `${t.title} is off`, onSuccess: onClose });
  const check = useAction(() => api.post<{ status: string }>(`${path}/refresh`), {
    ...again,
    success: (r) => (r.status === "ok" ? "You can take card payments now" : "The sign-up isn't finished yet"),
  });
  const reach = reachOf(t.category);
  const missing = t.fields.some((f) => f.required && !values[f.name]?.trim());
  const pending = t.tool === "stripe" && t.mode === "platform" && t.status !== "ok";
  const switchToOurs = async () => {
    const sure = await ask({
      title: `Use our account for ${t.title.toLowerCase().startsWith("your") ? "this" : t.title}?`,
      body:
        t.mode === "own"
          ? "Your own keys are deleted here. To go back you would have to enter them again."
          : (t.platform_note || "It works straight away.")
              .replace(/^Use ours: /, "")
              .replace(/^./, (c) => c.toUpperCase()),
      confirmLabel: "Use ours",
    });
    if (sure) ours.mutate();
  };
  return (
    <Sheet open onOpenChange={(o) => !o && onClose()} title={t.title} subtitle={about(t)}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center gap-2">
          <Pill word={toolWord(t)} />
          {t.last_error ? <span className="text-sm text-destructive">{t.last_error}</span> : null}
        </div>
        <Reach sees={reach.sees} does={reach.does} never={reach.never} />
        {pending ? (
          <Notice tone="warning">
            Finish the sign-up at {t.title}, then come back and check.
            <span className="mt-3 flex flex-wrap gap-2">
              <Button size="sm" loading={ours.isPending} disabled={!owner} onClick={() => ours.mutate()}>
                Continue the sign-up
              </Button>
              <Button size="sm" loading={check.isPending} disabled={!owner} onClick={() => check.mutate()}>
                Check now
              </Button>
            </span>
          </Notice>
        ) : null}
        {t.mode !== "platform" && t.platform_available ? (
          <div className="rounded-xl bg-muted p-4">
            <p className="text-sm font-medium">The easy way: use ours</p>
            <p className="mt-1 mb-3 text-sm text-foreground/80">
              {t.platform_note.replace(/^Use ours: /, "").replace(/^./, (c) => c.toUpperCase())}
            </p>
            <Button loading={ours.isPending} disabled={!owner} onClick={switchToOurs}>
              Use ours
            </Button>
          </div>
        ) : null}
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (!missing && owner) save.mutate();
          }}
        >
          <h3 className="text-sm font-semibold">
            {t.mode === "own" ? "Change your own account" : "Use your own account"}
          </h3>
          {t.fields.map((f) => (
            <KeyField
              key={f.name}
              tool={t.tool}
              f={f}
              known={t.settings}
              value={values[f.name] ?? ""}
              onChange={(v) => setValues({ ...values, [f.name]: v })}
            />
          ))}
          <p className="text-[13px] text-muted-foreground">
            It is tried out before it is saved. Secret keys are locked away and never shown again, not even to you.
          </p>
          <Button type="submit" variant="primary" disabled={missing || !owner} loading={save.isPending}>
            Test and connect
          </Button>
        </form>
        {t.webhook_url && t.mode === "own" ? (
          <div>
            <h3 className="mb-1.5 text-[13px] font-semibold text-foreground/80">
              Where {t.title} sends news about payments
            </h3>
            <p className="mb-2 text-sm break-all">{t.webhook_url}</p>
            <CopyButton text={t.webhook_url} label="Copy the address" done="Copied" />
          </div>
        ) : null}
        {owner ? null : <OwnerOnly />}
        {t.mode !== "off" ? (
          <Button
            variant="danger"
            disabled={!owner}
            loading={off.isPending}
            onClick={async () => {
              const sure = await ask({
                title: `Turn off ${t.title}?`,
                body:
                  t.category === "payments"
                    ? "Customers can't pay this way any more, and your keys are deleted here. Payments already made stay in your books."
                    : t.category === "email"
                      ? "Nothing is sent this way until you connect it again, and your sign-in details are deleted here."
                      : "Jobs that need it wait until you connect it again, and your keys are deleted here.",
                confirmLabel: "Turn it off",
                destructive: true,
              });
              if (sure) off.mutate();
            }}
          >
            Turn it off
          </Button>
        ) : null}
      </div>
    </Sheet>
  );
}
