/** Partners write skills here and offer them to businesses. Signed in, but not part of any business or of the desk. */
import { ArrowLeft } from "lucide-react";
import { useState } from "react";
import { HubPage, useParam } from "@/components/kit";
import { Mark, Wordmark } from "@/components/layout/side";
import { Button, Card, Field, Input, PageHeader, Skeleton } from "@/components/ui";
import { ApiError, api, errorMessage } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { formatPercent } from "@/lib/format";
import { Link, useNavigate } from "@/lib/nav";
import { useAction, useApi } from "@/lib/queries";
import { EarningsTab } from "./earnings";
import { Editor } from "./editor";
import { HowTab } from "./how";
import { SkillsTab } from "./skills";
import type { Mine } from "./types";
import { MARKET, ME } from "./words";

function Frame({ children, signedIn = true }: { children: React.ReactNode; signedIn?: boolean }) {
  return (
    <div className="min-h-screen bg-background px-4 py-6 sm:px-6 sm:py-10">
      <div className="mx-auto w-full max-w-4xl">
        <div className="mb-8 flex items-center justify-between gap-4 text-sm">
          <span className="flex min-w-0 items-center gap-2.5">
            <Mark>{BRAND.name.slice(-1)}</Mark>
            <Wordmark name={BRAND.name} note="For partners" />
          </span>
          {signedIn ? (
            <Link to="/" className="inline-flex items-center gap-1.5 text-foreground/80 hover:text-foreground">
              <ArrowLeft className="size-4 rtl:rotate-180" aria-hidden /> Back to your home
            </Link>
          ) : null}
        </div>
        <main>{children}</main>
      </div>
    </div>
  );
}

function Says({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Card className="px-6 py-10 text-center">
      <h1 className="font-display text-[28px] leading-tight font-semibold tracking-[-0.02em]">{title}</h1>
      <div className="mx-auto mt-2 max-w-md text-sm text-foreground/80">{children}</div>
    </Card>
  );
}

const button = "inline-flex h-11 items-center justify-center rounded-xl px-5 text-sm font-medium whitespace-nowrap";

export function Page() {
  const me = useApi<Mine>(ME);
  const [open, setOpen] = useParam("skill");
  const navigate = useNavigate();
  // To the list of skills, whichever tab the writing was started from.
  const home = () => navigate({ to: ".", search: {} as never, replace: true });
  const error = me.error instanceof ApiError ? me.error : null;

  if (error?.status === 401)
    return (
      <Frame signedIn={false}>
        <Says title="Sell a skill to businesses">
          <p>
            Write down how a piece of work is done, and businesses on {BRAND.name} can add it for a monthly price you
            set. Sign in to start.
          </p>
          <p className="mt-5 flex flex-wrap justify-center gap-3">
            <Link
              to={"/login" as string}
              search={{ next: "/sell-a-skill" } as never}
              className={`${button} bg-primary text-[var(--primary-foreground)]`}
            >
              Sign in
            </Link>
            <Link to={"/signup" as string} className={`${button} bg-accent hover:bg-muted`}>
              Make an account
            </Link>
          </p>
        </Says>
      </Frame>
    );
  if (error?.code === "not_partner")
    return (
      <Frame>
        <Join />
      </Frame>
    );
  if (me.error)
    return (
      <Frame>
        <Says title="This page can't open">
          <p>{errorMessage(me.error)}.</p>
          <Button className="mt-5" onClick={() => me.refetch()}>
            Try again
          </Button>
        </Says>
      </Frame>
    );
  if (!me.data)
    return (
      <Frame>
        <div className="space-y-3" aria-busy>
          <Skeleton className="h-16" />
          <Skeleton className="h-48" />
        </div>
      </Frame>
    );

  const mine = me.data;
  const skill = mine.listings.find((l) => l.id === open);
  if (open === "new" || skill)
    return (
      <Frame>
        <Editor key={open} mine={mine} skill={skill} onBack={home} />
      </Frame>
    );
  return (
    <Frame>
      <HubPage
        title={mine.partner.name}
        subtitle={`Skills you offer to businesses. Your share of what they pay is ${formatPercent(mine.partner.share_bp / 10_000, 0)}.`}
        actions={
          <Button variant="primary" onClick={() => setOpen("new")}>
            Write a skill
          </Button>
        }
        tabs={[
          { id: "skills", label: "Your skills", render: () => <SkillsTab mine={mine} onOpen={setOpen} /> },
          { id: "earnings", label: "Earnings", render: () => <EarningsTab mine={mine} /> },
          { id: "how", label: "How it works", render: () => <HowTab /> },
        ]}
      />
    </Frame>
  );
}

function Join() {
  const [name, setName] = useState("");
  const join = useAction(() => api.post(`${MARKET}/partners`, { name: name.trim() }), {
    invalidate: [ME],
    success: "You're in. Write your first skill.",
  });
  return (
    <div>
      <PageHeader
        title="Sell a skill to businesses"
        subtitle="You know how a piece of work is done well. Write it down once, and businesses can add it for a monthly price you set."
      />
      <Card className="mb-5 px-5 py-5">
        <ol className="list-decimal space-y-2 ps-5 text-sm">
          <li>You write the steps, what starts the work, and what the skill may suggest. No program code.</li>
          <li>We check it by machine at once, and then one of us reads it.</li>
          <li>Businesses find it and add it. They pay with their monthly bill.</li>
          <li>
            Your skill only ever suggests. The owner's own rules decide what happens, and you never see their records.
          </li>
        </ol>
      </Card>
      <Card className="px-5 py-5">
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (name.trim().length >= 2) join.mutate();
          }}
        >
          <Field label="The name businesses will see" className="min-w-0 flex-1 basis-60">
            {(id) => (
              <Input
                id={id}
                required
                minLength={2}
                maxLength={200}
                autoComplete="organization"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            )}
          </Field>
          <Button type="submit" variant="primary" loading={join.isPending} disabled={name.trim().length < 2}>
            Become a partner
          </Button>
        </form>
      </Card>
    </div>
  );
}
