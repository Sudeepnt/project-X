/** The ways that need setting up first: a WhatsApp number confirmed with a code, and notices in this browser. */
import { useState } from "react";
import { FormSheet, Loaded } from "@/components/kit";
import { Badge, Button, Field, Input, Switch } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api, errorMessage } from "@/lib/api";
import { canNotify, turnOnNotices } from "@/lib/phone";
import { useAction, useApi } from "@/lib/queries";
import { Notice, paths, Row } from "./parts";
import type { Channel, Channels } from "./types";

interface Props {
  bid: string;
  on: (channel: string) => boolean;
  set: (channel: string, wanted: boolean) => void;
  busy: boolean;
}

export function PhoneWays({ bid, on, set, busy }: Props) {
  const p = paths(bid);
  const ways = useApi<Channels>(p.channels);
  const [sheet, setSheet] = useState<{ channel?: Channel } | null>(null);
  const [why, setWhy] = useState<string | null>(null);
  const turnOn = useAction(
    async (key: string) => {
      const answer = await turnOnNotices(key);
      if (!answer.ok) return answer.why;
      await api.post(`${p.channels}/push`, { endpoint: answer.endpoint, label: thisDevice() });
      return null;
    },
    {
      invalidate: [p.channels],
      onSuccess: (problem) => {
        setWhy(problem);
        if (!problem && !on("push")) set("push", true);
      },
    },
  );
  return (
    <Loaded query={ways} rows={1}>
      {({ ready, channels }) => {
        const of = (kind: string) => channels.filter((c) => c.kind === kind);
        const numbers = of("whatsapp");
        const browsers = of("push");
        const { whatsapp, push } = ready;
        return (
          <>
            <Row
              title="WhatsApp"
              detail={
                !whatsapp.available
                  ? "WhatsApp is not set up here yet. The app and email work without it."
                  : whatsapp.inbound
                    ? "Decisions that wait for you come here too, and you can answer them with YES or NO. Anything that moves money still needs the app."
                    : "Decisions that wait for you come here too. You answer them in the app."
              }
            >
              {numbers.some((c) => c.verified) ? (
                <Switch
                  label="Write to me on WhatsApp"
                  checked={on("whatsapp")}
                  disabled={busy}
                  onCheckedChange={(v) => set("whatsapp", v)}
                />
              ) : null}
              {whatsapp.available ? (
                <Button size="sm" onClick={() => setSheet({})}>
                  {numbers.length ? "Add another number" : "Add my number"}
                </Button>
              ) : (
                <Badge>Not set up</Badge>
              )}
            </Row>
            {numbers.map((c) => (
              <ChannelRow key={c.id} bid={bid} channel={c} onCode={() => setSheet({ channel: c })} />
            ))}
            <Row
              title="Notices in a browser or on a phone"
              detail={
                !push.available || !push.public_key
                  ? "Browser notices are not set up here yet. The app and email work without them."
                  : canNotify()
                    ? "A short “something needs you” on this device, even when the app is closed. It never says what it is about."
                    : "This browser can't show notices. On an iPhone, add the app to the home screen first."
              }
            >
              {browsers.length ? (
                <Switch
                  label="Write to me with browser notices"
                  checked={on("push")}
                  disabled={busy}
                  onCheckedChange={(v) => set("push", v)}
                />
              ) : null}
              {push.available && push.public_key ? (
                <Button
                  size="sm"
                  disabled={!canNotify()}
                  loading={turnOn.isPending}
                  onClick={() => turnOn.mutate(push.public_key as string)}
                >
                  Turn on for this device
                </Button>
              ) : (
                <Badge>Not set up</Badge>
              )}
            </Row>
            {why ? (
              <li className="px-5 py-3">
                <Notice tone="warning">{why}</Notice>
              </li>
            ) : null}
            {browsers.map((c) => (
              <ChannelRow key={c.id} bid={bid} channel={c} />
            ))}
            {sheet ? (
              <li className="hidden">
                <WhatsAppSheet
                  bid={bid}
                  channel={sheet.channel}
                  onClose={() => setSheet(null)}
                  onConfirmed={() => {
                    setSheet(null);
                    if (!on("whatsapp")) set("whatsapp", true);
                  }}
                />
              </li>
            ) : null}
          </>
        );
      }}
    </Loaded>
  );
}

/** "Browser on Windows": enough to tell a person's devices apart in the list. */
function thisDevice(): string {
  const known = ["iPhone", "iPad", "Android", "Windows", "Mac", "Linux"].find((n) => navigator.userAgent.includes(n));
  return known ? `Browser on ${known}` : "A browser";
}

function ChannelRow({ bid, channel, onCode }: { bid: string; channel: Channel; onCode?: () => void }) {
  const p = paths(bid);
  const remove = useAction(() => api.delete(`${p.channels}/${channel.id}`), {
    invalidate: [p.channels],
    success: "Removed",
  });
  const askRemove = async () => {
    const sure = await ask({
      title: `Remove ${channel.label}?`,
      body: "Nothing more is sent there. You can add it again at any time.",
      confirmLabel: "Remove",
      destructive: true,
    });
    if (sure) remove.mutate();
  };
  return (
    <Row
      title={
        <span className="flex flex-wrap items-center gap-2 ps-4 text-[14px]">
          {channel.label}
          {channel.verified ? <Badge tone="good">Connected</Badge> : <Badge tone="warning">Waiting for the code</Badge>}
        </span>
      }
    >
      {!channel.verified && onCode ? (
        <Button size="sm" variant="primary" onClick={onCode}>
          Enter the code
        </Button>
      ) : null}
      <Button size="sm" variant="ghost" loading={remove.isPending} onClick={askRemove}>
        Remove
      </Button>
    </Row>
  );
}

/** Two steps in one sheet: the number, then the code that was sent to it. */
function WhatsAppSheet({
  bid,
  channel: started,
  onClose,
  onConfirmed,
}: {
  bid: string;
  /** A number already given that still waits for its code. */
  channel?: Channel;
  onClose: () => void;
  onConfirmed: () => void;
}) {
  const p = paths(bid);
  const [channel, setChannel] = useState<Channel | null>(started ?? null);
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const send = useAction(() => api.post<Channel>(`${p.channels}/whatsapp`, { phone: phone.trim() }), {
    invalidate: [p.channels],
    success: "Code sent on WhatsApp",
    onSuccess: (c) => {
      setChannel(c);
      setCode("");
    },
  });
  const confirm = useAction(() => api.post(`${p.channels}/${channel?.id}/confirm`, { code: code.trim() }), {
    invalidate: [p.channels],
    success: "WhatsApp connected",
    onSuccess: onConfirmed,
  });
  if (!channel)
    return (
      <FormSheet
        open
        onClose={onClose}
        title="Reach me on WhatsApp"
        subtitle="We send a code to the number, so only you can connect it."
        submit="Send me a code"
        pending={send.isPending}
        disabled={phone.trim().length < 6}
        onSubmit={() => send.mutate()}
      >
        <Field
          label="Your WhatsApp number"
          hint="With the country code, starting with a plus sign."
          error={send.error ? errorMessage(send.error) : null}
        >
          {(id) => (
            <Input
              id={id}
              type="tel"
              autoFocus
              autoComplete="tel"
              maxLength={30}
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
            />
          )}
        </Field>
      </FormSheet>
    );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Type the code"
      subtitle={`We sent a six-digit code to ${channel.label}. It lasts 15 minutes.`}
      submit="Connect"
      pending={confirm.isPending}
      disabled={code.trim().length < 4}
      onSubmit={() => confirm.mutate()}
    >
      <Field label="Code" error={confirm.error ? errorMessage(confirm.error) : null}>
        {(id) => (
          <Input
            id={id}
            inputMode="numeric"
            autoFocus
            autoComplete="one-time-code"
            maxLength={10}
            className="tabular"
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
        )}
      </Field>
      <Button
        variant="plain"
        loading={send.isPending}
        onClick={() => (phone.trim() ? send.mutate() : setChannel(null))}
      >
        {phone.trim() ? "Send the code again" : "Send a new code"}
      </Button>
    </FormSheet>
  );
}
