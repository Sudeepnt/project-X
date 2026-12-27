/** A published policy (privacy, terms, cookies), as a customer reads it. No sign-in; always the latest version. */

import { Loaded } from "@/components/kit";
import { PublicFrame } from "@/components/public";
import { ApiError } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { formatDate, sentence } from "@/lib/format";
import { useParams } from "@/lib/nav";
import { useApi } from "@/lib/queries";

interface PublicPolicy {
  kind: string;
  version: number;
  published_at: string | null;
  body: string;
}

const NAMES: Record<string, string> = {
  privacy: "Privacy policy",
  terms: "Terms of service",
  cookies: "Cookie notice",
};
const FULL_DATE = { day: "numeric", month: "long", year: "numeric" } as const;

function Text({ policy }: { policy: PublicPolicy }) {
  // The first line is the document's own heading; the rest reads as paragraphs.
  const [first, ...rest] = policy.body.trim().split(/\n\s*\n/);
  const heading = first && first.length <= 120 && !first.includes("\n") ? first : null;
  const paragraphs = heading ? rest : [first ?? "", ...rest];
  return (
    <article className="px-6 py-8 sm:px-10">
      <p className="text-[13px] font-medium text-muted-foreground">{NAMES[policy.kind] ?? sentence(policy.kind)}</p>
      <h1 className="mt-1 font-display text-[30px] leading-tight font-semibold tracking-[-0.02em] break-words">
        {heading ?? NAMES[policy.kind] ?? sentence(policy.kind)}
      </h1>
      <p className="mt-1 text-[13px] text-muted-foreground">
        {policy.published_at
          ? `Version ${policy.version}, published ${formatDate(policy.published_at, FULL_DATE)}`
          : `Version ${policy.version}`}
      </p>
      <div className="mt-6 space-y-4 text-[15px] leading-relaxed text-foreground">
        {paragraphs.map((p, i) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: the paragraphs of a published text never move
          <p key={i} className="break-words whitespace-pre-wrap">
            {p}
          </p>
        ))}
      </div>
    </article>
  );
}

export function Page() {
  const { slug, kind } = useParams({ strict: false }) as { slug?: string; kind?: string };
  const query = useApi<PublicPolicy>(
    slug && kind ? `/api/v1/public/policies/${encodeURIComponent(slug)}/${encodeURIComponent(kind)}` : null,
  );
  const missing = query.error instanceof ApiError && query.error.status === 404;
  return (
    <PublicFrame wide top note={`Published with ${BRAND.name}`}>
      {missing || !slug || !kind ? (
        <div className="px-6 py-14 text-center">
          <h1 className="font-display text-[26px] leading-tight font-semibold tracking-[-0.02em]">
            Nothing is published here
          </h1>
          <p className="mx-auto mt-2 max-w-sm text-sm text-foreground/80">
            This business has not published this policy, or the link is incomplete. Ask them for the right link.
          </p>
        </div>
      ) : (
        <div className={query.data ? undefined : "p-6"}>
          <Loaded query={query} rows={4}>
            {(policy) => <Text policy={policy} />}
          </Loaded>
        </div>
      )}
    </PublicFrame>
  );
}
