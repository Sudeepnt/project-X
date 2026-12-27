/** Extra skills: what others made for this to do, what each may see and do, and the ones in use here. */
import { Link } from "@tanstack/react-router";
import { Sparkles, Star } from "lucide-react";
import { useState } from "react";
import { Facts, Loaded, Section, useParam } from "@/components/kit";
import { Badge, Button, Card, EmptyState, Select, Sheet } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { areaPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { formatDate, formatDateTime, formatMoney, formatNumber, sentence } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { CopyButton, extrasPaths, GoPath, Notice, OwnerOnly, Pill, Reach, useIsOwner } from "./parts";
import type { Install, Signal, Skill, SkillDetail } from "./types";
import { departmentWord, mostWord } from "./words";

const CATALOG = "/api/v1/marketplace/packs";
const price = (s: { price_minor: number; currency: string }) =>
  s.price_minor ? `${formatMoney(s.price_minor, s.currency)} a month` : "Free";
const stars = (n: number) => `${new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 }).format(n)} out of 5`;

export function SkillsTab({ bid }: { bid: string }) {
  const catalog = useApi<{ items: Skill[] }>(CATALOG);
  const mine = useApi<{ items: Install[] }>(bpath(bid, "/marketplace/installs"));
  const owner = useIsOwner(bid);
  const [open, setOpen] = useParam("skill");
  const [department, setDepartment] = useState("");
  const active = (mine.data?.items ?? []).filter((i) => i.status === "active");
  const install = active.find((i) => i.listing_id === open);
  return (
    <>
      {active.length ? (
        <Section title="In use here" flush>
          <ul className="divide-y divide-border border-t border-border">
            {active.map((i) => (
              <li key={i.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-4">
                <div className="min-w-0 flex-1 basis-60">
                  <p className="text-sm font-medium">{i.title ?? "A skill that is no longer offered"}</p>
                  <p className="text-sm text-foreground/80">
                    {i.proposed === 0
                      ? "Hasn't suggested anything yet"
                      : i.proposed === 1
                        ? "Suggested 1 thing so far"
                        : `Suggested ${formatNumber(i.proposed)} things so far`}
                    {i.rating ? `. You gave it ${i.rating} out of 5` : ""}
                  </p>
                </div>
                <Button onClick={() => setOpen(i.listing_id)} aria-label={`Open ${i.title ?? "this skill"}`}>
                  Open
                </Button>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}
      <Section
        title="Skills you can add"
        subtitle="Made by other companies and checked by us. A skill only suggests: what it wants to do follows the same approval rules as everything else."
      >
        <Loaded query={catalog} rows={3}>
          {(d) => {
            const departments = [...new Set(d.items.map((s) => s.module))].sort();
            const shown = d.items.filter((s) => !department || s.module === department);
            if (!d.items.length)
              return (
                <EmptyState
                  icon={<Sparkles className="size-5" aria-hidden />}
                  title="No extra skills on offer yet"
                  body="When someone makes one and it passes our check, it shows up here with its price and what it may do."
                />
              );
            return (
              <>
                {departments.length > 1 ? (
                  <Select
                    aria-label="For which part of the business"
                    className="mb-4 w-auto"
                    value={department}
                    onChange={(e) => setDepartment(e.target.value)}
                  >
                    <option value="">Every part of the business</option>
                    {departments.map((m) => (
                      <option key={m} value={m}>
                        {departmentWord(m)}
                      </option>
                    ))}
                  </Select>
                ) : null}
                <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                  {shown.map((s) => {
                    const here = active.some((i) => i.listing_id === s.id);
                    return (
                      <Card key={s.id} className="flex flex-col gap-2 p-4">
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <span className="font-medium">{s.title}</span>
                          {here ? <Badge tone="good">In use</Badge> : null}
                        </div>
                        <p className="text-[13px] text-muted-foreground">
                          {departmentWord(s.module)}
                          {s.partner ? `, by ${s.partner}` : ""}
                        </p>
                        <p className="line-clamp-3 flex-1 text-sm text-foreground/80">{s.description}</p>
                        <p className="text-sm">
                          {price(s)}
                          {s.rating ? <span className="text-muted-foreground">, {stars(s.rating)}</span> : null}
                        </p>
                        <div>
                          <Button size="sm" onClick={() => setOpen(s.id)} aria-label={`See what it does: ${s.title}`}>
                            See what it does
                          </Button>
                        </div>
                      </Card>
                    );
                  })}
                </div>
              </>
            );
          }}
        </Loaded>
        <p className="mt-4 text-[13px] text-muted-foreground">
          Do you make something other businesses could use?{" "}
          <Link to={"/sell-a-skill" as never} className="text-link">
            Sell a skill here
          </Link>
        </p>
      </Section>
      {open ? (
        <SkillSheet key={open} bid={bid} id={open} install={install} owner={owner} onClose={() => setOpen(null)} />
      ) : null}
    </>
  );
}

interface Handover {
  url: string;
  secret: string;
}

function SkillSheet({
  bid,
  id,
  install,
  owner,
  onClose,
}: {
  bid: string;
  id: string;
  install: Install | undefined;
  owner: boolean;
  onClose: () => void;
}) {
  const gone = install && !install.available;
  const skill = useApi<SkillDetail>(gone ? null : `${CATALOG}/${id}`);
  const [handover, setHandover] = useState<Handover | null>(null);
  const again = { invalidate: [...extrasPaths(bid, "/marketplace"), CATALOG] };
  const add = useAction(
    (s: SkillDetail) =>
      api.post<{ signals: Handover }>(bpath(bid, "/marketplace/installs"), {
        listing_id: s.id,
        confirm_cost: s.price_minor > 0,
      }),
    { ...again, success: "Added", onSuccess: (r) => setHandover(r.signals) },
  );
  const title = skill.data?.title ?? install?.title ?? "One moment";
  const yes = async (s: SkillDetail) => {
    const sure = await ask({
      title: `Add ${s.title}?`,
      body: `${s.price_minor ? `It costs ${price(s)}, on your bill for this product. ` : "It is free. "}It may see and do only what is listed here, and you can remove it whenever you like.`,
      confirmLabel: s.price_minor ? `Add it for ${price(s)}` : "Add it",
    });
    if (sure) add.mutate(s);
  };
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={title}
      subtitle={
        skill.data
          ? `${departmentWord(skill.data.module)}${skill.data.partner ? `, by ${skill.data.partner}` : ""}`
          : undefined
      }
    >
      {handover ? (
        <Notice tone="good">
          <p className="font-medium">It is added.</p>
          <p className="mt-1">
            If its maker asks for them, give these two to them now. The key is shown only this once; without it the
            skill still works, but can't get news from its maker's own system.
          </p>
          <p className="mt-2 text-[13px] break-all">{handover.url}</p>
          <span className="mt-2 flex flex-wrap gap-2">
            <CopyButton text={handover.url} label="Copy the address" done="Address copied" />
            <CopyButton text={handover.secret} label="Copy the key" done="Key copied" />
          </span>
        </Notice>
      ) : null}
      {gone ? (
        <Notice>This skill is no longer offered. It is still in use here until you remove it.</Notice>
      ) : (
        <Loaded query={skill} rows={4}>
          {(s) => (
            <div className="space-y-6">
              <p className="text-sm">{s.description}</p>
              <Reach
                sees={s.may_see.map((x) => (
                  <span key={x.key}>
                    Each time this happens: {x.what.charAt(0).toLowerCase() + x.what.slice(1)}
                    {x.details.length ? (
                      <span className="block text-[13px] text-muted-foreground">
                        With it: {x.details.map((d) => sentence(d.replace(/_id$/, "")).toLowerCase()).join(", ")}
                      </span>
                    ) : null}
                  </span>
                ))}
                does={s.may_do.map((x) => (
                  <span key={x.key}>
                    {x.title}
                    <span className="block text-[13px] text-foreground/80">
                      {[
                        x.description,
                        mostWord(x.most),
                        x.moves_money ? "It moves money." : "",
                        x.can_be_undone ? "It can be undone." : "It can't be undone.",
                      ]
                        .filter(Boolean)
                        .join(" ")}
                    </span>
                  </span>
                ))}
                never={
                  s.compliance_rules.length
                    ? `It also adds these deadlines to your list: ${s.compliance_rules.join(", ")}.`
                    : "Nothing else of yours is shared with whoever made it."
                }
              />
              <Facts
                rows={[
                  ["Price", price(s)],
                  ["Rating", s.rating ? stars(s.rating) : "Nobody rated it yet"],
                  ["Added by", s.installs === 1 ? "1 business" : `${formatNumber(s.installs)} businesses`],
                  ["Does well when", s.graded_by ? `there are more ${s.graded_by}` : null],
                  ["Works in", s.country ? countryName(s.country) : "Every country"],
                ]}
              />
              {s.playbook.length ? (
                <details className="rounded-xl p-4 ring-1 ring-border">
                  <summary className="cursor-pointer text-sm font-medium">How it works, in its maker's words</summary>
                  <ol className="mt-3 list-decimal space-y-1.5 ps-5 text-sm text-foreground/80">
                    {s.playbook.map((line) => (
                      <li key={line}>{line}</li>
                    ))}
                  </ol>
                </details>
              ) : null}
              {install ? null : owner ? (
                <Button variant="primary" loading={add.isPending} onClick={() => yes(s)}>
                  Add this skill
                </Button>
              ) : (
                <OwnerOnly />
              )}
            </div>
          )}
        </Loaded>
      )}
      {install ? (
        <div className="mt-6 space-y-6 border-t border-border pt-6">
          <InUse bid={bid} i={install} title={title} owner={owner} onGone={onClose} />
        </div>
      ) : null}
    </Sheet>
  );
}

function countryName(code: string): string {
  try {
    return new Intl.DisplayNames(undefined, { type: "region" }).of(code) ?? code;
  } catch {
    return code;
  }
}

function InUse({
  bid,
  i,
  title,
  owner,
  onGone,
}: {
  bid: string;
  i: Install;
  title: string;
  owner: boolean;
  onGone: () => void;
}) {
  const path = bpath(bid, `/marketplace/installs/${i.id}`);
  const news = useApi<{ items: Signal[] }>(`${path}/signals`);
  const again = { invalidate: [bpath(bid, "/marketplace/installs"), CATALOG] };
  const rate = useAction((n: number) => api.post(`${path}/rating`, { stars: n }), { ...again, success: "Thank you" });
  const drop = useAction(() => api.delete(path), { ...again, success: "Removed", onSuccess: onGone });
  return (
    <>
      <Facts
        rows={[
          ["In use since", formatDate(i.installed_at)],
          ["Things it suggested", formatNumber(i.proposed)],
        ]}
      />
      {owner ? (
        <div>
          <h3 className="mb-2 text-[13px] font-semibold text-foreground/80">How good is it?</h3>
          <div className="flex gap-1">
            {[1, 2, 3, 4, 5].map((n) => (
              <button
                key={n}
                type="button"
                aria-label={n === 1 ? "1 star" : `${n} stars`}
                aria-pressed={i.rating === n}
                disabled={rate.isPending}
                className="grid size-10 place-items-center rounded-lg text-warning hover:bg-muted"
                onClick={() => rate.mutate(n)}
              >
                <Star className="size-5" fill={(i.rating ?? 0) >= n ? "currentColor" : "none"} aria-hidden />
              </button>
            ))}
          </div>
        </div>
      ) : null}
      <div>
        <h3 className="mb-2 text-[13px] font-semibold text-foreground/80">News it received from its maker</h3>
        <Loaded query={news} rows={1}>
          {(d) =>
            d.items.length ? (
              <ul className="space-y-2 text-sm">
                {d.items.map((s) => (
                  <li key={s.id} className="flex flex-wrap items-center justify-between gap-2">
                    <span className="min-w-0 break-words">
                      {sentence(s.kind)}
                      {s.ref ? <span className="text-muted-foreground">, {s.ref}</span> : null}
                    </span>
                    <span className="flex items-center gap-2">
                      <Pill word={{ label: sentence(s.status), tone: "neutral" }} />
                      <span className="text-[13px] text-muted-foreground">{formatDateTime(s.at)}</span>
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted-foreground">None yet. Most skills don't need any.</p>
            )
          }
        </Loaded>
      </div>
      <p className="text-sm text-foreground/80">
        What it suggests waits for you like everything else. How far each kind of action may go is set under{" "}
        <GoPath path={areaPath(bid, "settings", "autonomy")}>Settings</GoPath>.
      </p>
      {owner ? (
        <Button
          variant="danger"
          loading={drop.isPending}
          onClick={async () => {
            const sure = await ask({
              title: `Remove ${title}?`,
              body: `It stops seeing and suggesting anything at once, and the deadlines it added go too.${i.price_minor ? " This month's price stays on your bill; the next month isn't charged." : ""}`,
              confirmLabel: "Remove it",
              destructive: true,
            });
            if (sure) drop.mutate();
          }}
        >
          Remove this skill
        </Button>
      ) : null}
    </>
  );
}
