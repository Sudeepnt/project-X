/** Privacy: who is asked, how long a visitor is remembered, the plain-site share, and forgetting everyone. */
import { Section } from "@/components/kit";
import { Button, Field, Select, Switch } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { useAction } from "@/lib/queries";
import { sitePath, sitesPath, useLivePatch } from "./data";
import type { LiveState, Site } from "./types";

/** The usual choices, kept to what the server allows, with the current value always among them. */
function choices(usual: number[], current: number, [min, max]: [number, number]): number[] {
  return [...new Set([...usual, current])].filter((n) => n >= min && n <= max).sort((a, b) => a - b);
}

export function PrivacyView({ bid, site, state }: { bid: string; site: Site; state: LiveState }) {
  const patch = useLivePatch(bid, site.id);
  const forget = useAction(() => api.delete<{ forgotten: number }>(sitePath(bid, site.id, "/live/visitors")), {
    invalidate: [sitesPath(bid)],
    success: (r) =>
      r?.forgotten === 1
        ? "The website forgot 1 visitor"
        : r?.forgotten
          ? `The website forgot ${r.forgotten} visitors`
          : "There was nobody to forget",
  });
  const s = state.settings;
  const always = s.consent === "always";
  return (
    <>
      <Section
        title="Privacy"
        subtitle="Most owners never change these. The standard choices follow the law where your visitors are."
      >
        <div className="space-y-6">
          <div className="flex items-start gap-4">
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">Ask every visitor before remembering them</p>
              <p className="mt-0.5 text-[13px] text-foreground/80">{s.consent_say}</p>
              <p className="mt-1 text-xs text-muted-foreground">
                {always
                  ? "On: nothing is remembered until a visitor says yes. Only the owner can switch this back off."
                  : "Off: visitors are asked first only where the law needs it. Everyone else is told, and can say no."}
              </p>
            </div>
            <Switch
              checked={always}
              disabled={patch.isPending}
              onCheckedChange={(on) => patch.mutate({ consent: on ? "always" : "auto" })}
              label="Ask every visitor before remembering them"
            />
          </div>

          <div className="grid gap-5 sm:grid-cols-2">
            <Field
              label="Forget a visitor after"
              hint="Counted from their last visit. Making it longer is the owner's choice."
            >
              {(id) => (
                <Select
                  id={id}
                  value={String(s.retention_days)}
                  disabled={patch.isPending}
                  onChange={(e) => patch.mutate({ retention_days: Number(e.target.value) })}
                >
                  {choices([30, 90, 180, 365], s.retention_days, state.limits.retention_days).map((d) => (
                    <option key={d} value={d}>
                      {d} days
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field
              label="Keep a share of visitors on the plain site"
              hint="They never see a nudge. Comparing them with the rest shows honestly whether the living site brings more enquiries."
            >
              {(id) => (
                <Select
                  id={id}
                  value={String(s.holdout_percent)}
                  disabled={patch.isPending}
                  onChange={(e) => patch.mutate({ holdout_percent: Number(e.target.value) })}
                >
                  {choices([0, 10, 20, 50], s.holdout_percent, state.limits.holdout_percent).map((p) => (
                    <option key={p} value={p}>
                      {p === 0 ? "Nobody: everyone gets the living site" : `${p} in every 100 visitors`}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          </div>

          <p className="rounded-xl bg-muted px-4 py-3 text-[13px] text-foreground/80">
            The site never stores what a visitor types, their address or details of their browser. A visitor can read
            what is remembered and be forgotten from the foot of every page. A browser that asks not to be tracked is
            not remembered at all.
          </p>
        </div>
      </Section>

      <Section
        title="Forget everyone now"
        subtitle="Deletes what the website remembers about every visitor. The counts under Results stay."
      >
        <Button
          variant="danger"
          loading={forget.isPending}
          onClick={async () => {
            const yes = await ask({
              title: "Forget every visitor?",
              body: "The welcome backs stop for everyone the site remembers today, and people who wrote to you are no longer tied to their visits. This cannot be undone. Only the owner can do this.",
              confirmLabel: "Forget everyone",
              destructive: true,
            });
            if (yes) forget.mutate();
          }}
        >
          Forget everyone
        </Button>
      </Section>
    </>
  );
}
