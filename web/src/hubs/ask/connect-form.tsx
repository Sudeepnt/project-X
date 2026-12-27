/** Connecting a mailbox: by signing in with its provider, or with an address and a password. */
import { useState } from "react";
import { FormSheet } from "@/components/kit";
import { Button, Field, Input } from "@/components/ui";
import { ApiError, api, errorMessage } from "@/lib/api";
import { useAction } from "@/lib/queries";
import { Notice, paths } from "./parts";
import type { Mailbox, Mailboxes } from "./types";

const PROVIDERS = [
  { id: "google", label: "Sign in with Google" },
  { id: "microsoft", label: "Sign in with Microsoft" },
] as const;

/** Only the providers this install can sign in with; nothing when there are none. */
export function SignInButtons({ bid, signIn, only }: { bid: string; signIn: Mailboxes["sign_in"]; only?: string }) {
  const start = useAction(
    (provider: string) => api.post<{ url: string }>(`${paths(bid).mailboxes}/sign-in/${provider}`),
    { onSuccess: ({ url }) => window.location.assign(url) },
  );
  return PROVIDERS.filter((p) => signIn[p.id] && (!only || only === p.id)).map((p) => (
    <Button
      key={p.id}
      variant="primary"
      loading={start.isPending && start.variables === p.id}
      onClick={() => start.mutate(p.id)}
    >
      {p.label}
    </Button>
  ));
}

const port = (v: string) => (v.trim() ? Number(v) : undefined);

export function ConnectForm({
  bid,
  address: known,
  signIn,
  onClose,
  onDone,
}: {
  bid: string;
  /** Set when an address that is already here is connected again. */
  address?: string;
  signIn: Mailboxes["sign_in"];
  onClose: () => void;
  onDone: () => void;
}) {
  const p = paths(bid);
  const [f, setF] = useState({
    address: known ?? "",
    password: "",
    username: "",
    imap_host: "",
    imap_port: "",
    smtp_host: "",
    smtp_port: "",
  });
  const set = (key: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [key]: e.target.value });
  const connect = useAction(
    () =>
      api.post<Mailbox>(p.mailboxes, {
        address: f.address.trim(),
        password: f.password,
        username: f.username.trim() || undefined,
        imap_host: f.imap_host.trim() || undefined,
        imap_port: port(f.imap_port),
        smtp_host: f.smtp_host.trim() || undefined,
        smtp_port: port(f.smtp_port),
      }),
    { invalidate: [p.mailboxes, p.mail], success: "Mailbox connected", onSuccess: onDone },
  );
  const microsoft = connect.error instanceof ApiError && connect.error.code === "sign_in_with_microsoft";
  return (
    <FormSheet
      open
      onClose={onClose}
      title={known ? "Connect it again" : "Connect a mailbox"}
      subtitle="Reading and sending are both tried first. Nothing is saved unless both work."
      submit={connect.isPending ? "Trying to read and send" : "Connect"}
      pending={connect.isPending}
      disabled={!f.address.trim() || !f.password}
      onSubmit={() => connect.mutate()}
    >
      {!known && (signIn.google || signIn.microsoft) ? (
        <div className="flex flex-wrap gap-2 pb-1">
          <SignInButtons bid={bid} signIn={signIn} />
        </div>
      ) : null}
      <Field label="Email address">
        {(id) => (
          <Input
            id={id}
            type="email"
            required
            autoComplete="off"
            readOnly={!!known}
            value={f.address}
            onChange={set("address")}
          />
        )}
      </Field>
      <Field
        label="Password"
        hint="For Gmail this is an “app password”, not your usual one: Google Account, Security, 2-Step Verification, App passwords. It is kept locked away and never shown again."
      >
        {(id) => (
          <Input
            id={id}
            type="password"
            required
            autoComplete="new-password"
            maxLength={500}
            value={f.password}
            onChange={set("password")}
          />
        )}
      </Field>
      <details className="rounded-xl bg-muted px-4 py-3">
        <summary className="cursor-pointer text-sm font-medium select-none">My mail runs on its own server</summary>
        <p className="mt-1 text-[13px] text-muted-foreground">
          Leave these empty and the servers are found from the address. Your mail provider's help pages list them.
        </p>
        <div className="mt-3 space-y-3">
          <Field label="Sign-in name, if it is not the address">
            {(id) => <Input id={id} autoComplete="off" value={f.username} onChange={set("username")} />}
          </Field>
          <Server
            label="Incoming mail server"
            host={f.imap_host}
            port={f.imap_port}
            onHost={set("imap_host")}
            onPort={set("imap_port")}
          />
          <Server
            label="Outgoing mail server"
            host={f.smtp_host}
            port={f.smtp_port}
            onHost={set("smtp_host")}
            onPort={set("smtp_port")}
          />
        </div>
      </details>
      {connect.error ? (
        <Notice tone="critical">
          {errorMessage(connect.error)}
          {microsoft && !signIn.microsoft ? (
            <p className="mt-1">
              Signing in with Microsoft isn't set up here yet, so this address can't be connected today.
            </p>
          ) : null}
          {microsoft && signIn.microsoft ? (
            <div className="mt-2">
              <SignInButtons bid={bid} signIn={signIn} only="microsoft" />
            </div>
          ) : null}
        </Notice>
      ) : null}
    </FormSheet>
  );
}

type OnChange = (e: { target: { value: string } }) => void;
function Server({
  label,
  host,
  port: number,
  onHost,
  onPort,
}: {
  label: string;
  host: string;
  port: string;
  onHost: OnChange;
  onPort: OnChange;
}) {
  return (
    <div className="flex gap-3">
      <Field label={label} className="min-w-0 flex-1">
        {(id) => <Input id={id} autoComplete="off" maxLength={253} value={host} onChange={onHost} />}
      </Field>
      <Field label="Port" className="w-24">
        {(id) => <Input id={id} type="number" min={1} max={65535} value={number} onChange={onPort} />}
      </Field>
    </div>
  );
}
