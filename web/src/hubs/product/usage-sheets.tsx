/** Connecting the business's own app or shop, and choosing the steps to count. */
import { ArrowDown, ArrowUp, Copy, Plus, X } from "lucide-react";
import { useId, useRef, useState } from "react";
import { toast } from "sonner";
import { FormSheet, Loaded } from "@/components/kit";
import { Button, Field, Input, Sheet, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { bpath, useAction, useApi } from "@/lib/queries";
import type { Usage } from "./types";
import { Note } from "./words";

const KEY = "/product/analytics/key";

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast.success("Copied");
  } catch {
    toast.error("Your browser did not allow copying. Select the text and copy it yourself.");
  }
}

export function ConnectSheet({ bid, onClose }: { bid: string; onClose: () => void }) {
  // Owners and admins only: for anyone else the server says so, and that sentence is shown.
  const key = useApi<{ key: string }>(bpath(bid, KEY));
  const renew = useAction(() => api.post(bpath(bid, KEY)), {
    invalidate: [bpath(bid, KEY)],
    success: "New address made. The old one no longer works.",
  });
  const askRenew = async () => {
    const sure = await ask({
      title: "Make a new address?",
      body: "The old one stops working at once. No numbers arrive until the new one is put in its place.",
      confirmLabel: "Make a new address",
      destructive: true,
    });
    if (sure) renew.mutate();
  };
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Connect your app or shop"
      subtitle="This part is for whoever built or looks after it. Send them what is below."
    >
      <Loaded query={key} rows={2}>
        {(k) => {
          const address = `${window.location.origin}/api/v1/public/analytics/${k.key}`;
          const example = [
            `curl -X POST ${address} \\`,
            `  -H "Content-Type: application/json" \\`,
            `  -d '{"events": [{"name": "signed_up", "user": "customer-42"}]}'`,
          ].join("\n");
          return (
            <div className="space-y-5">
              <Field
                label="The address to send to"
                hint="Treat it like a password: anyone who has it can send numbers."
              >
                {(id) => (
                  <div className="flex gap-2">
                    <Input id={id} readOnly value={address} onFocus={(e) => e.target.select()} />
                    <Button icon={<Copy className="size-4" aria-hidden />} onClick={() => copy(address)}>
                      Copy
                    </Button>
                  </div>
                )}
              </Field>
              <Field label="An example">
                {(id) => (
                  <Textarea
                    id={id}
                    readOnly
                    className="min-h-36 break-all font-mono text-[13px]"
                    value={example}
                    onFocus={(e) => e.target.select()}
                  />
                )}
              </Field>
              <Button icon={<Copy className="size-4" aria-hidden />} onClick={() => copy(example)}>
                Copy the example
              </Button>
              <Note>
                <strong className="font-medium">Name</strong> is what the person did, always spelled the same way.{" "}
                <strong className="font-medium">User</strong> is any steady number or code for that person. It is
                scrambled when it arrives, so we never keep who they are.
              </Note>
              <Note>
                Send it from your server, not from the page in the visitor's browser: calls from a browser are refused.
                Up to 500 things can go in one call.
              </Note>
              <div className="border-t border-border pt-4">
                <p className="mb-2 text-[13px] text-muted-foreground">If the address got out, make a new one.</p>
                <Button loading={renew.isPending} onClick={askRenew}>
                  Make a new address
                </Button>
              </div>
            </div>
          );
        }}
      </Loaded>
    </Sheet>
  );
}

const MOST = 10;

export function StepsSheet({ bid, usage, onClose }: { bid: string; usage: Usage; onClose: () => void }) {
  const next = useRef(0);
  const row = (name: string) => ({ key: next.current++, name });
  const [steps, setSteps] = useState(() => usage.funnel.map((s) => row(s.step)));
  const suggestions = useId();
  const names = steps.map((s) => s.name.trim());
  const twice = names.some((n, i) => n !== "" && names.indexOf(n) !== i);
  const save = useAction(() => api.put(bpath(bid, "/product/analytics/funnel"), { funnel: names }), {
    invalidate: [bpath(bid, "/product/analytics")],
    success: "Steps saved",
    onSuccess: onClose,
  });
  const swap = (a: number, b: number) =>
    setSteps((now) => {
      const copyOf = [...now];
      const [x, y] = [copyOf[a], copyOf[b]];
      if (x && y) [copyOf[a], copyOf[b]] = [y, x];
      return copyOf;
    });
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Change the steps"
      subtitle="The path you hope people take, first step first. For example: signed up, first order, second order."
      submit="Save the steps"
      pending={save.isPending}
      disabled={names.some((n) => !n) || twice}
      onSubmit={() => save.mutate()}
    >
      <datalist id={suggestions}>
        {usage.events.map((e) => (
          <option key={e.name} value={e.name} />
        ))}
      </datalist>
      <ol className="space-y-2">
        {steps.map((s, n) => (
          <li key={s.key} className="flex items-center gap-1">
            <Input
              aria-label={`Step ${n + 1}`}
              list={suggestions}
              value={s.name}
              maxLength={80}
              autoCapitalize="none"
              spellCheck={false}
              onChange={(e) =>
                setSteps((now) => now.map((x) => (x.key === s.key ? { ...x, name: e.target.value } : x)))
              }
            />
            <Button
              size="icon"
              variant="ghost"
              aria-label={`Move step ${n + 1} up`}
              disabled={n === 0}
              onClick={() => swap(n, n - 1)}
            >
              <ArrowUp className="size-4" aria-hidden />
            </Button>
            <Button
              size="icon"
              variant="ghost"
              aria-label={`Move step ${n + 1} down`}
              disabled={n === steps.length - 1}
              onClick={() => swap(n, n + 1)}
            >
              <ArrowDown className="size-4" aria-hidden />
            </Button>
            <Button
              size="icon"
              variant="ghost"
              aria-label={`Remove step ${n + 1}`}
              disabled={steps.length === 1}
              onClick={() => setSteps((now) => now.filter((x) => x.key !== s.key))}
            >
              <X className="size-4" aria-hidden />
            </Button>
          </li>
        ))}
      </ol>
      {twice ? (
        <p className="text-[13px] text-destructive" role="alert">
          The same step is there twice.
        </p>
      ) : null}
      <Button
        size="sm"
        icon={<Plus className="size-4" aria-hidden />}
        disabled={steps.length >= MOST}
        onClick={() => setSteps((now) => [...now, row("")])}
      >
        Add a step
      </Button>
      <Note>
        Use the names exactly as your app or shop sends them.
        {usage.events.length ? " Start typing to pick from the ones that have arrived." : null}
      </Note>
    </FormSheet>
  );
}
