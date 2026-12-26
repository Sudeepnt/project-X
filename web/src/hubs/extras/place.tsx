/** How money and dates are written here, and in which part of the world the data is kept. */
import { Facts, Loaded, Section } from "@/components/kit";
import { areaPath } from "@/hubs/registry";
import { formatDate, formatDateTime, formatMoney } from "@/lib/format";
import { bpath, useApi } from "@/lib/queries";
import { GoPath } from "./parts";
import type { Business } from "./types";

interface Region {
  region: string;
  deployment_region: string;
  can_change: boolean;
  note: string;
}
const REGIONS: Record<string, string> = {
  us: "United States",
  eu: "European Union",
  in: "India",
  uk: "United Kingdom",
  ap: "Asia and the Pacific",
};
const country = (code: string) => {
  try {
    return new Intl.DisplayNames(undefined, { type: "region" }).of(code) ?? code;
  } catch {
    return code;
  }
};
const zoneNow = (zone: string) => {
  try {
    return new Intl.DateTimeFormat(undefined, {
      timeZone: zone,
      weekday: "long",
      hour: "numeric",
      minute: "2-digit",
    }).format(new Date());
  } catch {
    return null;
  }
};

export function PlaceTab({ bid }: { bid: string }) {
  const business = useApi<Business>(bpath(bid, ""));
  const region = useApi<Region>(bpath(bid, "/region"));
  const now = new Date().toISOString();
  return (
    <>
      <Section
        title="Money and dates"
        subtitle="Your books, reminders and reports use these. How they look on screen also follows the language of your browser."
      >
        <Loaded query={business} rows={3}>
          {(b) => (
            <>
              <Facts
                rows={[
                  ["Country", country(b.country)],
                  [
                    "Money is written like this",
                    <span key="m" className="tabular">
                      {formatMoney(123456789, b.currency)}
                    </span>,
                  ],
                  ["A day is written like this", formatDate(now)],
                  ["A moment is written like this", formatDateTime(now)],
                  ["Your day follows the clock of", b.timezone.replace(/_/g, " ")],
                  ["There it is now", zoneNow(b.timezone)],
                ]}
              />
              <p className="mt-4 text-[14px]">
                <GoPath path={areaPath(bid, "settings", "business")}>Change the country, currency or time zone</GoPath>
              </p>
            </>
          )}
        </Loaded>
      </Section>
      <Section title="Where your data is kept">
        <Loaded query={region} rows={2}>
          {(r) => (
            <div className="space-y-2 text-[14px]">
              <p className="text-[15px] font-medium">{REGIONS[r.region] ?? r.region.toUpperCase()}</p>
              <p className="text-text-2">
                {r.can_change
                  ? "You can still choose another region."
                  : "This was fixed when the business was made, and it can't be switched with a button. To move, you download everything, make the business again in the other region, and bring your records in there."}
              </p>
              <p>
                <GoPath path={areaPath(bid, "office", "backups")}>Download everything</GoPath>
              </p>
            </div>
          )}
        </Loaded>
      </Section>
    </>
  );
}
