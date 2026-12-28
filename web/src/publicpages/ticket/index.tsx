/** One question, as the customer who asked it sees it: what was said, a box to write back, and "it's solved". */
import { useEffect, useState } from "react";
import { Composer, Conversation, Rating } from "@/components/chat";
import { Loaded } from "@/components/kit";
import { Message, PublicFrame } from "@/components/public";
import { Badge, Button } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { Link, useParams } from "@/lib/nav";
import { useAction, useApi } from "@/lib/queries";

interface Theirs {
  business: string;
  help_page: string | null;
  number: number | null;
  subject: string;
  status: string;
  rating: number | null;
  messages: { id: string; from: "you" | "them"; text: string; ai: boolean; at: string | null }[];
}

export function Page() {
  const { token } = useParams({ strict: false }) as { token: string };
  const path = `/api/v1/public/ticket/${encodeURIComponent(token)}`;
  const q = useApi<Theirs>(path, { refetchInterval: 20_000 });
  // The address is the key to this conversation: it isn't passed on to other sites, or listed.
  useEffect(() => {
    const tag = document.createElement("meta");
    tag.name = "robots";
    tag.content = "noindex";
    document.head.append(tag);
    return () => tag.remove();
  }, []);
  if (q.error instanceof ApiError && q.error.status === 404 && !q.data)
    return (
      <PublicFrame note={`Made with ${BRAND.name}`}>
        <Message mood="stopped" title="This page is no longer here">
          The link may be cut short, or the question was closed some time ago. Write to the business again and they will
          pick it up.
        </Message>
      </PublicFrame>
    );
  return (
    <PublicFrame note={`Made with ${BRAND.name}`} wide top>
      <div className="p-5 sm:p-7">
        <Loaded query={q}>{(t) => <Talk t={t} path={path} />}</Loaded>
      </div>
    </PublicFrame>
  );
}

function Talk({ t, path }: { t: Theirs; path: string }) {
  const [text, setText] = useState("");
  const reply = useAction(() => api.post(`${path}/reply`, { text: text.trim() }), {
    invalidate: [path],
    success: "Sent",
    onSuccess: () => setText(""),
  });
  const solved = useAction((rating: number | null) => api.post(`${path}/solved`, { rating }), { invalidate: [path] });
  const done = t.status === "solved";
  const send = () => text.trim() && !reply.isPending && reply.mutate();
  return (
    <>
      <header className="mb-6 border-b border-border pb-5">
        <p className="text-sm text-muted-foreground">
          {t.business}
          {t.number ? ` · question ${t.number}` : ""}
        </p>
        <h1 className="mt-1 text-xl leading-snug font-semibold tracking-[-0.02em] break-words">{t.subject}</h1>
        <p className="mt-2.5">
          {done ? (
            <Badge tone="good">Solved</Badge>
          ) : t.status === "waiting" ? (
            <Badge tone="accent">Answered</Badge>
          ) : (
            <Badge>We're on it</Badge>
          )}
        </p>
      </header>
      <Conversation
        label="Your conversation"
        said={t.messages.map((m) => ({
          id: m.id,
          side: m.from === "you" ? "us" : "them",
          who: m.from === "you" ? "You" : t.business,
          body: m.text,
          at: m.at,
          more: m.ai ? "Written with AI" : null,
        }))}
      />
      {done ? (
        <div className="mt-7 rounded-xl bg-muted p-5">
          <p className="mb-3 text-sm font-medium">{t.rating ? "Thank you for telling us" : "How did we do?"}</p>
          <Rating
            label="How happy you are, from 1 to 5"
            value={t.rating}
            pending={solved.isPending}
            onRate={(n) => solved.mutate(n)}
          />
          <p className="mt-2 text-[13px] text-muted-foreground">From 1, not at all happy, to 5, very happy.</p>
        </div>
      ) : null}
      <div className="mt-7">
        <Composer
          label="Write back"
          placeholder={done ? "Something still wrong? Write, and it opens again." : "Write back…"}
          rows={3}
          maxLength={5000}
          value={text}
          onChange={setText}
          onSend={send}
        >
          {done || t.status !== "waiting" ? (
            <span />
          ) : (
            <Button size="sm" loading={solved.isPending} onClick={() => solved.mutate(null)}>
              It's solved, thanks
            </Button>
          )}
          <Button size="sm" variant="primary" disabled={!text.trim()} loading={reply.isPending} onClick={send}>
            Send
          </Button>
        </Composer>
      </div>
      {t.help_page ? (
        <p className="mt-5 text-center text-[13px]">
          <Link to={t.help_page as string} className="font-medium text-link hover:underline">
            More answers from {t.business}
          </Link>
        </p>
      ) : null}
    </>
  );
}
