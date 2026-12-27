/** Who a business is and how to reach it: only what it already tells search engines about itself. No sign-in. */

import { Globe, Mail, Phone } from "lucide-react";
import type { ReactNode } from "react";
import { Loaded } from "@/components/kit";
import { PublicFrame } from "@/components/public";
import { ApiError } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { useParams } from "@/lib/nav";
import { useApi } from "@/lib/queries";

interface Facts {
  name: string;
  url?: string;
  description?: string;
  email?: string;
  telephone?: string;
}

/** The website as a link, only when it really is a web address. */
function website(url: string | undefined): { href: string; text: string } | null {
  try {
    const u = new URL(url && !url.includes("://") ? `https://${url}` : (url ?? ""));
    if (u.protocol !== "https:" && u.protocol !== "http:") return null;
    return { href: u.href, text: u.host + (u.pathname === "/" ? "" : u.pathname) };
  } catch {
    return null;
  }
}

function Line({ icon, href, children }: { icon: ReactNode; href: string; children: ReactNode }) {
  return (
    <li>
      <a
        href={href}
        rel="noopener noreferrer"
        className="flex min-h-11 items-center gap-3 rounded-xl bg-muted px-4 py-2.5 text-sm hover:bg-accent"
      >
        <span className="text-muted-foreground">{icon}</span>
        <span className="min-w-0 break-words">{children}</span>
      </a>
    </li>
  );
}

function About({ b }: { b: Facts }) {
  const site = website(b.url);
  return (
    <div className="px-6 py-8 sm:px-8">
      <h1 className="font-display text-[30px] leading-tight font-semibold tracking-[-0.02em] break-words">{b.name}</h1>
      {b.description ? (
        <p className="mt-2 text-[15px] whitespace-pre-line text-foreground/80">{b.description}</p>
      ) : null}
      {site || b.email || b.telephone ? (
        <ul className="mt-5 space-y-2">
          {site ? (
            <Line icon={<Globe className="size-5" aria-hidden />} href={site.href}>
              {site.text}
            </Line>
          ) : null}
          {b.email ? (
            <Line icon={<Mail className="size-5" aria-hidden />} href={`mailto:${b.email}`}>
              {b.email}
            </Line>
          ) : null}
          {b.telephone ? (
            <Line icon={<Phone className="size-5" aria-hidden />} href={`tel:${b.telephone.replace(/[^\d+]/g, "")}`}>
              {b.telephone}
            </Line>
          ) : null}
        </ul>
      ) : (
        <p className="mt-4 text-sm text-muted-foreground">This business hasn't said how to reach it yet.</p>
      )}
    </div>
  );
}

export function Page() {
  const { slug } = useParams({ strict: false }) as { slug?: string };
  const query = useApi<Facts>(slug ? `/api/v1/public/visibility/${encodeURIComponent(slug)}/organization.json` : null);
  const missing = query.error instanceof ApiError && query.error.status === 404;
  return (
    <PublicFrame top note={`Shown by ${BRAND.name}`}>
      {missing || !slug ? (
        <div className="px-6 py-14 text-center">
          <h1 className="font-display text-[26px] leading-tight font-semibold tracking-[-0.02em]">No business here</h1>
          <p className="mx-auto mt-2 max-w-sm text-sm text-foreground/80">
            The link may be incomplete, or the business has moved. Ask them for the right one.
          </p>
        </div>
      ) : (
        <div className={query.data ? undefined : "p-6"}>
          <Loaded query={query} rows={3}>
            {(b) => <About b={b} />}
          </Loaded>
        </div>
      )}
    </PublicFrame>
  );
}
