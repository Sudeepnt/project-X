/**
 * Home for someone let into part of the business (an accountant, a recruiter): their areas, what waits for
 * them and their notices. Nothing here asks the server for what this person may not see.
 */
import { ChevronRight } from "lucide-react";
import { Card, CardHeader } from "@/components/ui";
import { Link } from "@/lib/nav";
import { Hello, Waiting } from "./Cockpit";
import { visibleAreas } from "./places";
import type { CockpitData } from "./types";
import { Briefing } from "./Week";

export function PartHome({ bid, c }: { bid: string; c: CockpitData }) {
  const areas = visibleAreas({ role: "owner", areas: c.areas }).filter((a) => a.id !== "decisions");
  return (
    <div>
      <Hello c={c} />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div className="min-w-0 space-y-6">
          <Card>
            <CardHeader title="Your areas" subtitle={`What you look after at ${c.business.name}.`} />
            <ul className="divide-y divide-border pb-2">
              {areas.map((a) => (
                <li key={a.id}>
                  <Link
                    to={`/b/${bid}/${a.id}` as string}
                    className="flex items-center gap-3 px-5 py-3.5 hover:bg-muted"
                  >
                    <a.icon className="size-5 shrink-0 text-link" aria-hidden />
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-medium">{a.title}</span>
                      <span className="block text-[13px] text-muted-foreground">{a.blurb}</span>
                    </span>
                    <ChevronRight className="size-4 shrink-0 text-muted-foreground rtl:rotate-180" aria-hidden />
                  </Link>
                </li>
              ))}
            </ul>
          </Card>
          <Waiting bid={bid} c={c} />
        </div>
        <Briefing bid={bid} items={c.briefing} />
      </div>
    </div>
  );
}
